"""
Jarvis RAG SQLite Storage and Search Engine
Manages document metadata, chunk text, FTS5 full-text indexing, and vector similarity search.
"""

from __future__ import annotations
import os
import json
import sqlite3
import datetime
import threading
from typing import List, Dict, Any, Optional, Tuple
import numpy as np

from .chunker import TextChunk


class RAGStore:
    """Thread-safe SQLite storage for indexed files, text chunks, and embedding vectors."""

    def __init__(self, db_path: str):
        self.db_path = db_path
        self._lock = threading.RLock()
        os.makedirs(os.path.dirname(os.path.abspath(self.db_path)), exist_ok=True)
        self._init_db()

    def _get_connection(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.db_path, timeout=30.0)
        conn.execute("PRAGMA journal_mode=WAL;")
        conn.execute("PRAGMA synchronous=NORMAL;")
        conn.execute("PRAGMA foreign_keys=ON;")
        conn.row_factory = sqlite3.Row
        return conn

    def _init_db(self):
        with self._lock, self._get_connection() as conn:
            # Table: indexed_files
            conn.execute("""
                CREATE TABLE IF NOT EXISTS indexed_files (
                    file_path TEXT PRIMARY KEY,
                    drive TEXT,
                    mtime REAL,
                    size INTEGER,
                    indexed_at TEXT,
                    chunk_count INTEGER DEFAULT 0,
                    status TEXT DEFAULT 'indexed'
                );
            """)

            # Table: chunks
            conn.execute("""
                CREATE TABLE IF NOT EXISTS chunks (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    file_path TEXT,
                    chunk_index INTEGER,
                    content TEXT,
                    metadata_json TEXT,
                    embedding BLOB,
                    embedding_model TEXT,
                    FOREIGN KEY(file_path) REFERENCES indexed_files(file_path) ON DELETE CASCADE
                );
            """)

            # Index on file_path and drive for fast filtering
            conn.execute("CREATE INDEX IF NOT EXISTS idx_chunks_file_path ON chunks(file_path);")
            conn.execute("CREATE INDEX IF NOT EXISTS idx_files_drive ON indexed_files(drive);")

            # Virtual Table: chunks_fts (Full Text Search)
            conn.execute("""
                CREATE VIRTUAL TABLE IF NOT EXISTS chunks_fts USING fts5(
                    chunk_id UNINDEXED,
                    file_path UNINDEXED,
                    content
                );
            """)

            # Full-Laptop Catalog (ALL folders + ALL files across C, D, E)
            conn.execute("""
                CREATE TABLE IF NOT EXISTS catalog_entries (
                    path TEXT PRIMARY KEY,
                    name TEXT,
                    parent_dir TEXT,
                    entry_type TEXT,
                    drive TEXT,
                    extension TEXT,
                    size_bytes INTEGER,
                    mtime REAL,
                    updated_at TEXT
                );
            """)
            conn.execute("CREATE INDEX IF NOT EXISTS idx_catalog_type_drive ON catalog_entries(entry_type, drive);")
            conn.execute("""
                CREATE VIRTUAL TABLE IF NOT EXISTS catalog_fts USING fts5(
                    path UNINDEXED,
                    name,
                    parent_dir,
                    entry_type UNINDEXED
                );
            """)

            # Installed Applications + AppData Catalog
            conn.execute("""
                CREATE TABLE IF NOT EXISTS installed_apps (
                    app_id TEXT PRIMARY KEY,
                    name TEXT,
                    normalized_name TEXT,
                    version TEXT,
                    publisher TEXT,
                    install_location TEXT,
                    launch_target TEXT,
                    app_data_path TEXT,
                    source TEXT,
                    updated_at TEXT
                );
            """)
            conn.execute("""
                CREATE VIRTUAL TABLE IF NOT EXISTS apps_fts USING fts5(
                    app_id UNINDEXED,
                    name,
                    publisher,
                    install_location
                );
            """)
            conn.commit()

    # ── File Tracking & Incremental Scanning ─────────────────────────────────

    def get_indexed_file_map(self) -> Dict[str, Tuple[float, int]]:
        """Returns map of {file_path: (mtime, size)} for all currently indexed files."""
        with self._lock, self._get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("SELECT file_path, mtime, size FROM indexed_files")
            return {row["file_path"]: (row["mtime"], row["size"]) for row in cursor.fetchall()}

    def get_file_info(self, file_path: str) -> Optional[Dict[str, Any]]:
        with self._lock, self._get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("SELECT * FROM indexed_files WHERE file_path = ?", (file_path,))
            row = cursor.fetchone()
            return dict(row) if row else None

    def delete_file(self, file_path: str):
        """Remove file and all associated chunks and FTS entries."""
        with self._lock, self._get_connection() as conn:
            # Find chunk IDs first to delete from FTS5
            cursor = conn.cursor()
            cursor.execute("SELECT id FROM chunks WHERE file_path = ?", (file_path,))
            chunk_ids = [str(r["id"]) for r in cursor.fetchall()]

            if chunk_ids:
                # Delete from FTS5
                conn.execute(f"DELETE FROM chunks_fts WHERE chunk_id IN ({','.join(['?'] * len(chunk_ids))})", chunk_ids)

            # Delete from chunks and indexed_files
            conn.execute("DELETE FROM chunks WHERE file_path = ?", (file_path,))
            conn.execute("DELETE FROM indexed_files WHERE file_path = ?", (file_path,))
            conn.commit()

    def save_file_and_chunks(
        self,
        file_path: str,
        drive: str,
        mtime: float,
        size: int,
        chunks: List[TextChunk],
    ) -> List[int]:
        """
        Saves or updates file metadata and its text chunks.
        Returns list of newly assigned chunk IDs.
        """
        with self._lock, self._get_connection() as conn:
            # First remove any old records for this file
            self.delete_file(file_path)

            now_iso = datetime.datetime.now().isoformat()
            conn.execute("""
                INSERT INTO indexed_files (file_path, drive, mtime, size, indexed_at, chunk_count, status)
                VALUES (?, ?, ?, ?, ?, ?, 'indexed')
            """, (file_path, drive, mtime, size, now_iso, len(chunks)))

            chunk_ids = []
            for chunk in chunks:
                meta_str = json.dumps(chunk.metadata or {})
                cursor = conn.cursor()
                cursor.execute("""
                    INSERT INTO chunks (file_path, chunk_index, content, metadata_json)
                    VALUES (?, ?, ?, ?)
                """, (file_path, chunk.chunk_index, chunk.content, meta_str))
                chunk_id = cursor.lastrowid
                chunk_ids.append(chunk_id)

                # Add to FTS
                conn.execute("""
                    INSERT INTO chunks_fts (chunk_id, file_path, content)
                    VALUES (?, ?, ?)
                """, (str(chunk_id), file_path, chunk.content))

            conn.commit()
            return chunk_ids

    def save_files_batch(self, records: List[Dict[str, Any]]) -> int:
        """
        High-speed batched transaction to persist hundreds of files + chunks + FTS5 entries
        in a single SQLite commit. Returns total chunks written.
        Each record: {'file_path', 'drive', 'mtime', 'size', 'chunks': List[TextChunk]}
        """
        if not records:
            return 0
        total_chunks = 0
        now_iso = datetime.datetime.now().isoformat()
        with self._lock, self._get_connection() as conn:
            cursor = conn.cursor()
            fps = [rec["file_path"] for rec in records]
            placeholders = ",".join("?" * len(fps))
            cursor.execute(f"SELECT id FROM chunks WHERE file_path IN ({placeholders})", fps)
            old_ids = [str(r["id"]) for r in cursor.fetchall()]
            if old_ids:
                for i in range(0, len(old_ids), 500):
                    sub = old_ids[i : i + 500]
                    cursor.execute(f"DELETE FROM chunks_fts WHERE chunk_id IN ({','.join('?' * len(sub))})", sub)
                cursor.execute(f"DELETE FROM chunks WHERE file_path IN ({placeholders})", fps)
            cursor.execute(f"DELETE FROM indexed_files WHERE file_path IN ({placeholders})", fps)

            cursor.executemany(
                """
                INSERT INTO indexed_files (file_path, drive, mtime, size, indexed_at, chunk_count, status)
                VALUES (?, ?, ?, ?, ?, ?, 'indexed')
                """,
                [(r["file_path"], r["drive"], r["mtime"], r["size"], now_iso, len(r["chunks"])) for r in records],
            )
            fts_rows = []
            for rec in records:
                fp = rec["file_path"]
                for chunk in rec["chunks"]:
                    safe_content = chunk.content.encode("utf-8", errors="replace").decode("utf-8", errors="replace")
                    meta_str = json.dumps(chunk.metadata or {}, ensure_ascii=True)
                    cursor.execute(
                        "INSERT INTO chunks (file_path, chunk_index, content, metadata_json) VALUES (?, ?, ?, ?)",
                        (fp, chunk.chunk_index, safe_content, meta_str),
                    )
                    fts_rows.append((str(cursor.lastrowid), fp, safe_content))
                    total_chunks += 1
            if fts_rows:
                cursor.executemany("INSERT INTO chunks_fts (chunk_id, file_path, content) VALUES (?, ?, ?)", fts_rows)
            conn.commit()
        return total_chunks

    def save_catalog_batch(self, entries: List[Dict[str, Any]], clear_first: bool = False, skip_dedup_fts: bool = False) -> int:
        """Batch-insert folders & files across all drives into catalog_entries + catalog_fts."""
        if not entries and not clear_first:
            return 0
        now_iso = datetime.datetime.now().isoformat()
        with self._lock, self._get_connection() as conn:
            cursor = conn.cursor()
            if clear_first:
                cursor.execute("DELETE FROM catalog_entries")
                cursor.execute("DELETE FROM catalog_fts")

            if entries and not clear_first and not skip_dedup_fts:
                # Only deduplicate when updating an existing populated catalog incrementally
                cursor.execute("DELETE FROM catalog_fts WHERE path IN ({})".format(",".join("?" * len(entries))), [e["path"] for e in entries])

            cursor.executemany(
                """
                INSERT OR REPLACE INTO catalog_entries
                (path, name, parent_dir, entry_type, drive, extension, size_bytes, mtime, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                [
                    (
                        e["path"],
                        e["name"],
                        e["parent_dir"],
                        e["entry_type"],
                        e["drive"],
                        e.get("extension", ""),
                        e.get("size_bytes", 0),
                        e.get("mtime", 0.0),
                        now_iso,
                    )
                    for e in entries
                ],
            )
            cursor.executemany(
                """
                INSERT INTO catalog_fts (path, name, parent_dir, entry_type)
                VALUES (?, ?, ?, ?)
                """,
                [(e["path"], e["name"], e["parent_dir"], e["entry_type"]) for e in entries],
            )
            conn.commit()
        return len(entries)

    def save_apps_batch(self, apps: List[Dict[str, Any]], clear_first: bool = True) -> int:
        """Persist full inventory of installed applications & AppData paths into installed_apps + apps_fts."""
        now_iso = datetime.datetime.now().isoformat()
        with self._lock, self._get_connection() as conn:
            cursor = conn.cursor()
            if clear_first:
                cursor.execute("DELETE FROM installed_apps")
                cursor.execute("DELETE FROM apps_fts")

            for app in apps:
                cursor.execute(
                    """
                    INSERT OR REPLACE INTO installed_apps
                    (app_id, name, normalized_name, version, publisher, install_location, launch_target, app_data_path, source, updated_at)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        app["app_id"],
                        app["name"],
                        app["normalized_name"],
                        app.get("version", ""),
                        app.get("publisher", ""),
                        app.get("install_location", ""),
                        app.get("launch_target", ""),
                        app.get("app_data_path", ""),
                        app.get("source", ""),
                        now_iso,
                    ),
                )
                cursor.execute(
                    """
                    INSERT INTO apps_fts (app_id, name, publisher, install_location)
                    VALUES (?, ?, ?, ?)
                    """,
                    (app["app_id"], app["name"], app.get("publisher", ""), app.get("install_location", "")),
                )
            conn.commit()
        return len(apps)

    def search_catalog(
        self,
        query: str,
        entry_type: Optional[str] = None,
        drive_filter: Optional[str] = None,
        top_k: int = 10,
    ) -> List[Dict[str, Any]]:
        """Instant FTS5 + substring lookup across ALL indexed folders and files on the laptop."""
        sanitized = [w.strip() for w in query.replace('"', ' ').replace("'", " ").split() if len(w.strip()) >= 1]
        if not sanitized:
            return []

        raw_clean = " ".join(sanitized).lower()
        fts_and = " AND ".join([f'"{w}"*' for w in sanitized[:8]])
        fts_or = " OR ".join([f'"{w}"*' for w in sanitized[:8]])
        fts_queries = [fts_and] if len(sanitized) == 1 else [fts_and, fts_or]

        with self._lock, self._get_connection() as conn:
            cursor = conn.cursor()
            for fq in fts_queries:
                sql = """
                    SELECT e.path, e.name, e.parent_dir, e.entry_type, e.drive, e.extension, e.size_bytes
                    FROM catalog_fts
                    JOIN catalog_entries e ON e.path = catalog_fts.path
                    WHERE catalog_fts MATCH ?
                """
                params: list[Any] = [fq]
                if entry_type:
                    sql += " AND e.entry_type = ?"
                    params.append(entry_type)
                if drive_filter:
                    sql += " AND e.drive = ?"
                    params.append(drive_filter.upper())
                sql += """
                    ORDER BY
                        CASE WHEN lower(e.name) = ? THEN 0
                             WHEN lower(e.name) LIKE ? THEN 1
                             ELSE 2 END,
                        bm25(catalog_fts) ASC,
                        length(e.path) ASC
                    LIMIT ?
                """
                params.extend([raw_clean, f"%{raw_clean}%", top_k])

                try:
                    cursor.execute(sql, params)
                    rows = [dict(r) for r in cursor.fetchall()]
                    if rows:
                        return rows
                except Exception:
                    continue

            # LIKE fallback for punctuation/camelCase filenames
            like_pat = f"%{'%'.join(sanitized[:3])}%"
            sql_fb = "SELECT path, name, parent_dir, entry_type, drive, extension, size_bytes FROM catalog_entries WHERE lower(name) LIKE ?"
            fb_params: list[Any] = [like_pat.lower()]
            if entry_type:
                sql_fb += " AND entry_type = ?"
                fb_params.append(entry_type)
            if drive_filter:
                sql_fb += " AND drive = ?"
                fb_params.append(drive_filter.upper())
            sql_fb += " LIMIT ?"
            fb_params.append(top_k)
            cursor.execute(sql_fb, fb_params)
            return [dict(r) for r in cursor.fetchall()]

    def search_apps(self, query: str = "", top_k: int = 15) -> List[Dict[str, Any]]:
        """Lookup installed apps & AppData info from installed_apps."""
        with self._lock, self._get_connection() as conn:
            cursor = conn.cursor()
            if not query or not query.strip():
                cursor.execute(
                    "SELECT * FROM installed_apps ORDER BY name ASC LIMIT ?",
                    (top_k,),
                )
                return [dict(r) for r in cursor.fetchall()]

            clean = query.strip().lower()
            cursor.execute(
                """
                SELECT * FROM installed_apps
                WHERE normalized_name LIKE ? OR lower(name) LIKE ? OR lower(publisher) LIKE ?
                ORDER BY CASE WHEN normalized_name = ? THEN 0 WHEN normalized_name LIKE ? THEN 1 ELSE 2 END, length(name) ASC
                LIMIT ?
                """,
                (f"%{clean}%", f"%{clean}%", f"%{clean}%", clean, f"{clean}%", top_k),
            )
            return [dict(r) for r in cursor.fetchall()]

    def save_embeddings(self, chunk_ids: List[int], embeddings: List[List[float]], model_name: str):
        """Store embedding float vectors as binary blobs for chunks."""
        with self._lock, self._get_connection() as conn:
            for chunk_id, emb in zip(chunk_ids, embeddings):
                if not emb:
                    continue
                blob = np.array(emb, dtype=np.float32).tobytes()
                conn.execute("""
                    UPDATE chunks
                    SET embedding = ?, embedding_model = ?
                    WHERE id = ?
                """, (blob, model_name, chunk_id))
            conn.commit()

    def get_unembedded_chunks(self, limit: int = 100) -> List[Dict[str, Any]]:
        """Fetch chunks that do not yet have embeddings."""
        with self._lock, self._get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("""
                SELECT id, file_path, chunk_index, content
                FROM chunks
                WHERE embedding IS NULL
                ORDER BY id ASC
                LIMIT ?
            """, (limit,))
            return [dict(row) for row in cursor.fetchall()]

    # ── Search Capabilities ──────────────────────────────────────────────────

    def search_fts(self, query: str, top_k: int = 10, drive_filter: Optional[str] = None) -> List[Dict[str, Any]]:
        """Full text keyword search using SQLite FTS5 BM25 ranking."""
        # Sanitize query for FTS5 (avoid syntax errors with special chars)
        sanitized_words = [w.strip() for w in query.replace('"', ' ').replace("'", " ").split() if len(w.strip()) > 1]
        if not sanitized_words:
            return []

        fts_query = " OR ".join([f'"{w}"' for w in sanitized_words[:10]])

        with self._lock, self._get_connection() as conn:
            cursor = conn.cursor()
            sql = """
                SELECT c.id, c.file_path, c.chunk_index, c.content, c.metadata_json, f.drive,
                       bm25(chunks_fts) as score
                FROM chunks_fts
                JOIN chunks c ON c.id = CAST(chunks_fts.chunk_id AS INTEGER)
                JOIN indexed_files f ON f.file_path = c.file_path
                WHERE chunks_fts MATCH ?
            """
            params: list[Any] = [fts_query]

            if drive_filter:
                sql += " AND f.drive = ?"
                params.append(drive_filter.upper())

            sql += " ORDER BY score ASC LIMIT ?"
            params.append(top_k)

            try:
                cursor.execute(sql, params)
                results = []
                for row in cursor.fetchall():
                    results.append({
                        "id": row["id"],
                        "file_path": row["file_path"],
                        "chunk_index": row["chunk_index"],
                        "content": row["content"],
                        "metadata": json.loads(row["metadata_json"] or "{}"),
                        "drive": row["drive"],
                        "score": -float(row["score"]),  # Invert BM25 so higher is better
                        "match_type": "fts",
                    })
                return results
            except Exception as e:
                return []

    def search_vector(
        self,
        query_vector: List[float],
        top_k: int = 10,
        drive_filter: Optional[str] = None,
        min_similarity: float = 0.35,
    ) -> List[Dict[str, Any]]:
        """Dense semantic search using vector cosine similarity over stored embeddings."""
        q_vec = np.array(query_vector, dtype=np.float32)
        q_norm = np.linalg.norm(q_vec)
        if q_norm == 0:
            return []
        q_vec = q_vec / q_norm

        with self._lock, self._get_connection() as conn:
            cursor = conn.cursor()
            sql = """
                SELECT c.id, c.file_path, c.chunk_index, c.content, c.metadata_json, c.embedding, f.drive
                FROM chunks c
                JOIN indexed_files f ON f.file_path = c.file_path
                WHERE c.embedding IS NOT NULL
            """
            params: list[Any] = []
            if drive_filter:
                sql += " AND f.drive = ?"
                params.append(drive_filter.upper())

            cursor.execute(sql, params)
            rows = cursor.fetchall()
            if not rows:
                return []

            chunk_records = []
            vectors = []
            for row in rows:
                raw_blob = row["embedding"]
                if not raw_blob:
                    continue
                v = np.frombuffer(raw_blob, dtype=np.float32)
                vectors.append(v)
                chunk_records.append(row)

            if not vectors:
                return []

            vec_matrix = np.array(vectors, dtype=np.float32)
            # Normalize vectors
            norms = np.linalg.norm(vec_matrix, axis=1, keepdims=True)
            norms[norms == 0] = 1e-10
            normalized_matrix = vec_matrix / norms

            # Compute cosine similarities
            sims = np.dot(normalized_matrix, q_vec)

            # Sort top k
            top_indices = np.argsort(sims)[::-1][:top_k]

            results = []
            for idx in top_indices:
                sim = float(sims[idx])
                if sim < min_similarity:
                    continue
                row = chunk_records[idx]
                results.append({
                    "id": row["id"],
                    "file_path": row["file_path"],
                    "chunk_index": row["chunk_index"],
                    "content": row["content"],
                    "metadata": json.loads(row["metadata_json"] or "{}"),
                    "drive": row["drive"],
                    "score": sim,
                    "match_type": "vector",
                })
            return results

    def search_hybrid(
        self,
        query_text: str,
        query_vector: Optional[List[float]] = None,
        top_k: int = 5,
        drive_filter: Optional[str] = None,
    ) -> List[Dict[str, Any]]:
        """
        Hybrid search combining BM25 keyword matching and dense vector similarity.
        Uses Reciprocal Rank Fusion (RRF) for robust multi-signal ranking.
        """
        fts_hits = self.search_fts(query_text, top_k=top_k * 2, drive_filter=drive_filter)
        vec_hits = []
        if query_vector is not None:
            vec_hits = self.search_vector(query_vector, top_k=top_k * 2, drive_filter=drive_filter)

        if not vec_hits:
            return fts_hits[:top_k]
        if not fts_hits:
            return vec_hits[:top_k]

        # Reciprocal Rank Fusion (RRF)
        # RRF Score = sum(1.0 / (60 + rank))
        rrf_scores: Dict[int, float] = {}
        items_map: Dict[int, Dict[str, Any]] = {}

        for rank, hit in enumerate(fts_hits):
            cid = hit["id"]
            rrf_scores[cid] = rrf_scores.get(cid, 0.0) + (1.0 / (60.0 + rank + 1.0))
            items_map[cid] = hit

        for rank, hit in enumerate(vec_hits):
            cid = hit["id"]
            rrf_scores[cid] = rrf_scores.get(cid, 0.0) + (1.0 / (60.0 + rank + 1.0))
            if cid not in items_map:
                items_map[cid] = hit
            else:
                items_map[cid]["match_type"] = "hybrid"

        sorted_cids = sorted(rrf_scores.keys(), key=lambda cid: rrf_scores[cid], reverse=True)
        results = []
        for cid in sorted_cids[:top_k]:
            item = items_map[cid].copy()
            item["rrf_score"] = rrf_scores[cid]
            results.append(item)

        return results

    # ── Database Stats & Queries ──────────────────────────────────────────────

    def get_stats(self) -> Dict[str, Any]:
        """Summary of total files, chunks, and breakdown per drive."""
        with self._lock, self._get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("SELECT COUNT(*) as total_files FROM indexed_files")
            total_files = cursor.fetchone()["total_files"]

            cursor.execute("SELECT COUNT(*) as total_chunks FROM chunks")
            total_chunks = cursor.fetchone()["total_chunks"]

            cursor.execute("SELECT COUNT(*) as embedded_chunks FROM chunks WHERE embedding IS NOT NULL")
            embedded_chunks = cursor.fetchone()["embedded_chunks"]

            cursor.execute("SELECT drive, COUNT(*) as cnt FROM indexed_files GROUP BY drive")
            drive_breakdown = {row["drive"]: row["cnt"] for row in cursor.fetchall()}

            cursor.execute("SELECT indexed_at FROM indexed_files ORDER BY indexed_at DESC LIMIT 1")
            last_indexed_row = cursor.fetchone()
            last_indexed = last_indexed_row["indexed_at"] if last_indexed_row else None

            cursor.execute("SELECT COUNT(*) as c FROM catalog_entries WHERE entry_type = 'file'")
            catalog_files = cursor.fetchone()["c"]

            cursor.execute("SELECT COUNT(*) as c FROM catalog_entries WHERE entry_type = 'dir'")
            catalog_dirs = cursor.fetchone()["c"]

            cursor.execute("SELECT COUNT(*) as c FROM installed_apps")
            installed_apps_count = cursor.fetchone()["c"]

            return {
                "total_files": total_files,
                "total_chunks": total_chunks,
                "embedded_chunks": embedded_chunks,
                "drive_breakdown": drive_breakdown,
                "catalog_files": catalog_files,
                "catalog_dirs": catalog_dirs,
                "installed_apps": installed_apps_count,
                "last_indexed": last_indexed,
                "db_size_mb": round(os.path.getsize(self.db_path) / (1024 * 1024), 2) if os.path.exists(self.db_path) else 0,
            }

