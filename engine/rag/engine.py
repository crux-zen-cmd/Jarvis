"""
Jarvis RAG Engine
Unified interface for scanning drives, semantic retrieval, hybrid search, and context-grounded Q&A.
"""

from __future__ import annotations
import os
import re
from typing import List, Dict, Any, Optional, Tuple, Callable

from .config import RAGConfig, DEFAULT_RAG_CONFIG
from .store import RAGStore
from .embeddings import EmbeddingEngine
from .scanner import MultiDirectoryScanner
from .watcher import RAGFileWatcher


class JarvisRAG:
    """Master RAG coordinator for Jarvis."""

    def __init__(self, config: Optional[RAGConfig] = None):
        self.config = config or DEFAULT_RAG_CONFIG
        self.store = RAGStore(self.config.db_path)
        self.embeddings = EmbeddingEngine(
            model_name=self.config.embedding_model,
        )
        self.scanner = MultiDirectoryScanner(
            store=self.store,
            embeddings=self.embeddings,
            config=self.config,
        )
        self.watcher = RAGFileWatcher(
            store=self.store,
            embeddings=self.embeddings,
            config=self.config,
        )

    # ── Real-Time Watcher API ────────────────────────────────────────────────

    def start_watcher(self, paths: Optional[List[str]] = None):
        """Starts real-time continuous background auto-indexing."""
        target_paths = paths or self.scanner.get_default_scan_roots()
        self.watcher.start(target_paths)

    def stop_watcher(self):
        """Stops real-time watcher."""
        self.watcher.stop()

    # ── Indexing API ─────────────────────────────────────────────────────────

    def scan_drives(
        self,
        drives: Optional[List[str]] = None,
        background: bool = False,
        max_files: Optional[int] = None,
        embed: bool = False,
        on_progress: Optional[Callable[[Dict[str, Any]], None]] = None,
    ) -> Dict[str, Any]:
        """
        Scans drives (default C, D, E) plus full app/folder catalog.
        Defaults embed=False for bulk full-laptop indexing so all local files
        index rapidly into SQLite FTS5 without Gemini 429 rate-limit stalls.
        """
        target_drives = drives or self.config.default_drives
        if background:
            started = self.scanner.start_background_indexing(
                drives=target_drives,
                max_files=max_files,
                embed=embed,
                on_progress=on_progress,
            )
            return {"status": "started" if started else "already_running"}
        else:
            return self.scanner.run_full_laptop_ingest(
                drives=target_drives,
                max_files=max_files,
                embed=embed,
                on_progress=on_progress,
            )

    def ingest_full_laptop(
        self,
        drives: Optional[List[str]] = None,
        background: bool = False,
        embed: bool = False,
        on_progress: Optional[Callable[[Dict[str, Any]], None]] = None,
    ) -> Dict[str, Any]:
        """Index ALL installed apps, ALL folders & files, and ALL readable documents across C, D, E."""
        return self.scan_drives(
            drives=drives,
            background=background,
            embed=embed,
            on_progress=on_progress,
        )

    def search_catalog(
        self,
        query: str,
        entry_type: Optional[str] = None,
        drive_filter: Optional[str] = None,
        top_k: int = 10,
    ) -> List[Dict[str, Any]]:
        """Instant offline search across ALL laptop folders and files."""
        return self.store.search_catalog(
            query=query,
            entry_type=entry_type,
            drive_filter=drive_filter,
            top_k=top_k,
        )

    def search_apps(self, query: str = "", top_k: int = 15) -> List[Dict[str, Any]]:
        """Instant offline lookup across all installed applications & AppData."""
        return self.store.search_apps(query=query, top_k=top_k)

    def scan_directory(
        self,
        directory_path: str,
        background: bool = False,
        max_files: Optional[int] = None,
        on_progress: Optional[Callable[[Dict[str, Any]], None]] = None,
    ) -> Dict[str, Any]:
        """Indexes a specific folder path."""
        if not os.path.exists(directory_path):
            return {"status": "error", "message": f"Path '{directory_path}' does not exist"}

        if background:
            started = self.scanner.start_background_indexing(
                roots=[os.path.abspath(directory_path)],
                max_files=max_files,
                on_progress=on_progress,
            )
            return {"status": "started" if started else "already_running"}
        else:
            return self.scanner.run_indexing(
                roots=[os.path.abspath(directory_path)],
                max_files=max_files,
                on_progress=on_progress,
            )

    def stop_scan(self):
        """Aborts active background scan."""
        self.scanner.stop_scan()

    # ── Search & Retrieval ───────────────────────────────────────────────────

    def search(
        self,
        query: str,
        top_k: int = 5,
        drive_filter: Optional[str] = None,
        local_only: bool = False,
    ) -> List[Dict[str, Any]]:
        """
        Hybrid search over indexed personal and project files.
        When local_only=True, uses offline SQLite FTS5 (<10ms, zero network latency).
        Falls back smoothly to BM25 keyword matching if offline.
        """
        if not query or not query.strip():
            return []

        # Try generating query embedding for semantic vector search (unless local_only)
        query_vector = None
        if not local_only and self.embeddings.is_available:
            try:
                query_vector = self.embeddings.embed_query(query)
            except Exception as e:
                print(f"[Jarvis-RAG] Query embedding notice: {e}")

        # Execute hybrid / FTS search
        results = self.store.search_hybrid(
            query_text=query,
            query_vector=query_vector,
            top_k=top_k,
            drive_filter=drive_filter,
        )

        return results

    # ── Grounded Question-Answering (RAG) ────────────────────────────────────

    def ask(
        self,
        question: str,
        top_k: int = 5,
        drive_filter: Optional[str] = None,
        ai_provider: str = "gemini",
    ) -> Tuple[str, str, List[Dict[str, Any]]]:
        """
        Answers a user question grounded in retrieved documents from disks C, D, E.
        Returns (spoken_summary, full_answer, sources).
        """
        from ..brain import get_ai_response

        # Retrieve relevant chunks
        results = self.search(question, top_k=top_k, drive_filter=drive_filter)

        if not results:
            summary = "I searched your indexed files sir, but found no relevant documents."
            full = (
                f"I searched across your indexed files on drives {', '.join(self.config.default_drives)}, "
                f"but could not find any matching passages for: '{question}'.\n\n"
                "Tip: You can ask me to 'scan my drives' or index a specific directory if you added new files."
            )
            return summary, full, []

        # Construct context block with clean citations
        context_parts = []
        sources = []
        for idx, hit in enumerate(results, start=1):
            fpath = hit.get("file_path", "Unknown")
            fname = os.path.basename(fpath)
            content = hit.get("content", "").strip()
            score = hit.get("score", hit.get("rrf_score", 0.0))
            page = hit.get("metadata", {}).get("page_count", "")
            page_info = f" (Page {page})" if page else ""

            context_parts.append(
                f"--- SOURCE [{idx}]: {fname}{page_info} (Path: {fpath}) ---\n{content}\n"
            )
            sources.append({
                "source_id": idx,
                "filename": fname,
                "file_path": fpath,
                "snippet": content[:200] + ("..." if len(content) > 200 else ""),
                "score": score,
                "match_type": hit.get("match_type", "fts"),
            })

        context_text = "\n".join(context_parts)

        prompt = (
            f"You are Jarvis, answering the user based on their actual files on disk.\n"
            f"Use the following retrieved passages from the user's PC to answer the question.\n"
            f"Ground your answer strictly in these facts. If the information is not in the documents, "
            f"clearly state that.\n\n"
            f"RETRIEVED LOCAL DOCUMENTS:\n{context_text}\n\n"
            f"USER QUESTION: {question}\n\n"
            f"Provide your answer formatted as:\n"
            f"Summary: [1-2 concise spoken sentences summarizing the answer for voice output]\n"
            f"Full: [Detailed answer with exact facts, figures, steps, or code, referencing the source files like [1], [2]]"
        )

        try:
            summary, full = get_ai_response(
                prompt=prompt,
                ai_provider=ai_provider,
                include_history=False,
                save_to_history=True,
            )

            # Append sources list to the full response if not already present
            if sources and "Sources:" not in full:
                src_list = "\n\n**Sources:**\n" + "\n".join(
                    [f"- [{s['source_id']}] `{s['filename']}` ({s['file_path']})" for s in sources]
                )
                full += src_list

            return summary, full, sources

        except Exception as e:
            err_summary = "An error occurred while synthesizing the answer from your documents sir."
            err_full = f"Error querying AI model: {e}"
            return err_summary, err_full, sources

    # ── Status & Utilities ───────────────────────────────────────────────────

    def get_status(self) -> Dict[str, Any]:
        """Returns database counts, scanner status, and embedding availability."""
        stats = self.store.get_stats()
        return {
            "is_scanning": self.scanner.is_scanning,
            "watcher_active": self.watcher.is_active,
            "watched_paths": self.watcher.watched_paths,
            "embedding_available": self.embeddings.is_available,
            "embedding_model": self.config.embedding_model,
            "database_path": self.config.db_path,
            "default_drives": self.config.default_drives,
            **stats,
        }


# Global singleton instance
rag_engine = JarvisRAG()

