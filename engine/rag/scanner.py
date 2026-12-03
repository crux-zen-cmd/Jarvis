"""
Multi-Directory Scanner for Jarvis RAG
Traverses disks C, D, E (and custom folders) to incrementally discover, extract, and index documents.
"""

from __future__ import annotations
import os
import threading
import time
from typing import List, Set, Dict, Optional, Callable, Any

from .config import RAGConfig, DEFAULT_RAG_CONFIG
from .extractors import DocumentExtractor, ExtractedDocument
from .chunker import TextChunker, TextChunk
from .store import RAGStore
from .embeddings import EmbeddingEngine


class MultiDirectoryScanner:
    """Discovers and incrementally indexes documents across multiple drives and folders."""

    def __init__(
        self,
        store: RAGStore,
        embeddings: EmbeddingEngine,
        config: Optional[RAGConfig] = None,
    ):
        self.store = store
        self.embeddings = embeddings
        self.config = config or DEFAULT_RAG_CONFIG
        self.chunker = TextChunker(
            chunk_size=self.config.chunk_size,
            chunk_overlap=self.config.chunk_overlap,
        )

        self._scan_thread: Optional[threading.Thread] = None
        self._cancel_event = threading.Event()
        self._is_scanning = False
        self._last_progress: Dict[str, Any] = {}

    @property
    def is_scanning(self) -> bool:
        return self._is_scanning

    def stop_scan(self):
        """Signals current running scan to abort gracefully."""
        self._cancel_event.set()

    # ── Root Discovery ───────────────────────────────────────────────────────

    def get_default_scan_roots(self, drives: Optional[List[str]] = None) -> List[str]:
        """
        Calculates comprehensive personal & data scan roots across all drives (default C, D, E).
        On C:, captures all user personal directories and top-level user files without touching C:\\Windows.
        On D: and E:, captures the full drive root cleanly.
        """
        drives = [d.upper().replace(":", "") for d in (drives or self.config.default_drives)]
        roots: List[str] = []
        user_home = os.path.expanduser("~")
        skip_profile_sys = {
            "appdata", "application data", "cookies", "local settings",
            "nethood", "printhood", "recent", "sendto", "templates",
            "my documents", "start menu",
        }

        for drive in drives:
            drive_root = f"{drive}:\\"
            if not os.path.exists(drive_root):
                continue

            if drive == "C":
                try:
                    for item in os.listdir(user_home):
                        if item.startswith(".") or item.lower() in skip_profile_sys:
                            continue
                        full = os.path.join(user_home, item)
                        if os.path.isdir(full):
                            if not self._should_ignore_dir(item, full):
                                roots.append(full)
                        elif os.path.isfile(full) and not item.lower().startswith("ntuser"):
                            roots.append(full)
                except Exception:
                    pass
                for extra in (r"C:\Temp", r"C:\tmp", r"C:\MinGW"):
                    if os.path.exists(extra) and extra not in roots:
                        roots.append(extra)
            else:
                roots.append(drive_root)

        return roots

    def get_catalog_roots(self, drives: Optional[List[str]] = None) -> List[str]:
        """
        Roots for cataloging ALL personal folders & files across C, D, E.
        (Program Files & AppData apps are thoroughly cataloged in installed_apps.)
        """
        return list(self.get_default_scan_roots(drives))

    def _should_ignore_dir(self, dir_name: str, full_path: str) -> bool:
        """Determines if a directory should be skipped during walk."""
        lower_name = dir_name.lower()
        if lower_name in self.config.ignore_dirs:
            return True

        lower_path = full_path.lower()
        for kw in self.config.ignore_subpaths:
            if kw in lower_path:
                return True

        return False

    # ── Discovery & Scanning ─────────────────────────────────────────────────

    def discover_files(
        self,
        roots: List[str],
        max_files: Optional[int] = None,
        progress_cb: Optional[Callable[[str, int], None]] = None,
    ) -> List[str]:
        """
        Traverses given roots, applying filters and exclusions, to return candidate files.
        """
        discovered: List[str] = []
        exts = self.config.supported_extensions

        for root in roots:
            if self._cancel_event.is_set():
                break
            if not os.path.exists(root):
                continue

            if os.path.isfile(root):
                _, ext = os.path.splitext(root)
                if ext.lower() in exts:
                    discovered.append(root)
                continue

            for dirpath, dirnames, filenames in os.walk(root, topdown=True, followlinks=False):
                if self._cancel_event.is_set():
                    break

                # In-place modify dirnames to prune ignored subtrees immediately
                dirnames[:] = [
                    d for d in dirnames
                    if not d.startswith(".")
                    and not self._should_ignore_dir(d, os.path.join(dirpath, d))
                ]

                for fname in filenames:
                    if self._cancel_event.is_set():
                        break

                    _, ext = os.path.splitext(fname)
                    if ext.lower() not in exts:
                        continue

                    full_path = os.path.join(dirpath, fname)
                    discovered.append(full_path)

                    if progress_cb and len(discovered) % 100 == 0:
                        progress_cb(full_path, len(discovered))

                    if max_files and len(discovered) >= max_files:
                        return discovered

        return discovered

    def run_indexing(
        self,
        roots: Optional[List[str]] = None,
        drives: Optional[List[str]] = None,
        max_files: Optional[int] = None,
        embed: bool = True,
        on_progress: Optional[Callable[[Dict[str, Any]], None]] = None,
    ) -> Dict[str, Any]:
        """
        Executes an incremental scan and index pass.
        Returns final statistics.
        """
        self._is_scanning = True
        self._cancel_event.clear()
        start_time = time.time()

        if not roots:
            roots = self.get_default_scan_roots(drives)

        # Notify initial discovery
        if on_progress:
            on_progress({
                "stage": "discovering",
                "message": f"Scanning folders: {', '.join(roots)}",
                "files_scanned": 0,
                "files_indexed": 0,
            })

        # 1. Discover matching files
        discovered_files = self.discover_files(
            roots,
            max_files=max_files,
            progress_cb=lambda path, cnt: on_progress and on_progress({
                "stage": "discovering",
                "message": f"Discovered {cnt} files...",
                "current_file": path,
                "files_scanned": cnt,
            }),
        )

        if self._cancel_event.is_set():
            self._is_scanning = False
            return {"status": "cancelled", "files_discovered": len(discovered_files)}

        # 2. Check incremental status against DB
        indexed_map = self.store.get_indexed_file_map()
        discovered_set = set(discovered_files)

        # Prune deleted files that were in roots
        deleted_count = 0
        for old_file in list(indexed_map.keys()):
            # Only prune if old_file belongs to one of the active roots
            if any(old_file.startswith(r) for r in roots):
                if not os.path.exists(old_file):
                    self.store.delete_file(old_file)
                    deleted_count += 1

        # 3. Filter only new or modified files
        files_to_index: List[str] = []
        for fpath in discovered_files:
            try:
                stat = os.stat(fpath)
                mtime = stat.st_mtime
                size = stat.st_size

                if fpath not in indexed_map:
                    files_to_index.append(fpath)
                else:
                    old_mtime, old_size = indexed_map[fpath]
                    if abs(mtime - old_mtime) > 1.0 or size != old_size:
                        files_to_index.append(fpath)
            except Exception:
                continue

        total_to_process = len(files_to_index)
        processed_count = 0
        chunks_indexed_total = 0

        # 4. Extract and index files in fast batched transactions
        pending_embed_chunks: List[int] = []
        pending_embed_texts: List[str] = []
        pending_records: List[Dict[str, Any]] = []
        BATCH_COMMIT_SIZE = 200

        for idx, file_path in enumerate(files_to_index):
            if self._cancel_event.is_set():
                break

            doc = DocumentExtractor.extract(file_path, max_size_bytes=self.config.max_file_size_bytes)
            if not doc:
                continue

            chunks = self.chunker.chunk_document(
                file_path=file_path,
                content=doc.content,
                base_metadata={
                    "filename": doc.filename,
                    "drive": doc.drive,
                    "extension": doc.extension,
                    "page_count": doc.page_count,
                    **doc.metadata,
                },
            )

            if chunks:
                if embed and self.embeddings.is_available:
                    chunk_ids = self.store.save_file_and_chunks(
                        file_path=file_path,
                        drive=doc.drive,
                        mtime=doc.mtime,
                        size=doc.size_bytes,
                        chunks=chunks,
                    )
                    chunks_indexed_total += len(chunks)
                    for cid, chunk in zip(chunk_ids, chunks):
                        pending_embed_chunks.append(cid)
                        pending_embed_texts.append(chunk.content)
                    if len(pending_embed_chunks) >= self.config.batch_embed_size:
                        self._flush_embeddings(pending_embed_chunks, pending_embed_texts)
                        pending_embed_chunks.clear()
                        pending_embed_texts.clear()
                else:
                    pending_records.append({
                        "file_path": file_path,
                        "drive": doc.drive,
                        "mtime": doc.mtime,
                        "size": doc.size_bytes,
                        "chunks": chunks,
                    })
                    if len(pending_records) >= BATCH_COMMIT_SIZE:
                        chunks_indexed_total += self.store.save_files_batch(pending_records)
                        pending_records.clear()

            processed_count += 1
            if (processed_count % 100 == 0 or (idx + 1) % 500 == 0 or idx + 1 == total_to_process):
                if on_progress:
                    on_progress({
                        "stage": "indexing",
                        "message": f"Processed {idx + 1}/{total_to_process} docs ({processed_count} extracted, {chunks_indexed_total} chunks)",
                        "current_file": file_path,
                        "files_scanned": len(discovered_files),
                        "files_indexed": processed_count,
                        "total_to_process": total_to_process,
                        "chunks_total": chunks_indexed_total,
                    })

        if pending_records:
            chunks_indexed_total += self.store.save_files_batch(pending_records)
            pending_records.clear()

        # Flush any remaining embeddings
        if embed and pending_embed_chunks and self.embeddings.is_available:
            self._flush_embeddings(pending_embed_chunks, pending_embed_texts)

        elapsed = round(time.time() - start_time, 2)
        stats = self.store.get_stats()
        result = {
            "status": "completed" if not self._cancel_event.is_set() else "cancelled",
            "time_seconds": elapsed,
            "roots": roots,
            "files_discovered": len(discovered_files),
            "files_processed": processed_count,
            "files_deleted_pruned": deleted_count,
            "chunks_created": chunks_indexed_total,
            "db_stats": stats,
        }

        self._last_progress = result
        self._is_scanning = False

        if on_progress:
            on_progress({
                "stage": "done",
                "message": f"Scan finished in {elapsed}s: {processed_count} files updated, {chunks_indexed_total} chunks created.",
                **result,
            })

        return result

    def _flush_embeddings(self, chunk_ids: List[int], texts: List[str]):
        """Generates embeddings and writes to RAGStore."""
        if not chunk_ids or not texts:
            return
        vectors = self.embeddings.embed_texts(texts, batch_size=len(texts))
        self.store.save_embeddings(
            chunk_ids=chunk_ids,
            embeddings=vectors,
            model_name=self.config.embedding_model,
        )

    def discover_installed_apps(self) -> List[Dict[str, Any]]:
        """
        Collect ALL installed applications, Store/UWP packages, Start Menu shortcuts,
        Registry Uninstall entries, App Paths, and matched AppData directories.
        """
        import subprocess
        import winreg

        apps_map: Dict[str, Dict[str, Any]] = {}
        local_appdata = os.path.expandvars(r"%LOCALAPPDATA%")
        roaming_appdata = os.path.expandvars(r"%APPDATA%")

        def _guess_appdata(app_name: str) -> str:
            tokens = [t for t in app_name.lower().split() if len(t) >= 3]
            for base in (local_appdata, roaming_appdata):
                if not os.path.isdir(base):
                    continue
                try:
                    for entry in os.listdir(base):
                        el = entry.lower()
                        if el in app_name.lower() or any(t == el for t in tokens):
                            p = os.path.join(base, entry)
                            if os.path.isdir(p):
                                return p
                except Exception:
                    pass
            return ""

        def _add_app(name: str, launch_target: str = "", install_loc: str = "", publisher: str = "", version: str = "", source: str = ""):
            clean_name = (name or "").strip()
            if not clean_name:
                return
            norm = clean_name.lower().strip()
            existing = apps_map.get(norm)
            if existing:
                if launch_target and not existing["launch_target"]:
                    existing["launch_target"] = launch_target
                if install_loc and not existing["install_location"]:
                    existing["install_location"] = install_loc
                if publisher and not existing["publisher"]:
                    existing["publisher"] = publisher
                if version and not existing["version"]:
                    existing["version"] = version
                return
            apps_map[norm] = {
                "app_id": f"{norm}::{source}",
                "name": clean_name,
                "normalized_name": norm,
                "version": version,
                "publisher": publisher,
                "install_location": install_loc,
                "launch_target": launch_target,
                "app_data_path": _guess_appdata(clean_name),
                "source": source,
            }

        # 1. Registry Uninstall Entries (HKLM, WOW6432Node, HKCU)
        uninstall_paths = [
            (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall"),
            (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\WOW6432Node\Microsoft\Windows\CurrentVersion\Uninstall"),
            (winreg.HKEY_CURRENT_USER, r"SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall"),
        ]
        for rk, sk in uninstall_paths:
            try:
                with winreg.OpenKey(rk, sk) as kh:
                    cnt = winreg.QueryInfoKey(kh)[0]
                    for i in range(cnt):
                        try:
                            sub_name = winreg.EnumKey(kh, i)
                            with winreg.OpenKey(kh, sub_name) as ah:
                                def _val(k):
                                    try:
                                        return str(winreg.QueryValueEx(ah, k)[0]).strip()
                                    except Exception:
                                        return ""
                                dname = _val("DisplayName")
                                if not dname:
                                    continue
                                loc = _val("InstallLocation")
                                icon = _val("DisplayIcon").split(",")[0].strip('"')
                                target = icon if (icon.lower().endswith(".exe") and os.path.exists(icon)) else ""
                                _add_app(
                                    name=dname,
                                    launch_target=target or loc,
                                    install_loc=loc,
                                    publisher=_val("Publisher"),
                                    version=_val("DisplayVersion"),
                                    source="registry_uninstall",
                                )
                        except Exception:
                            continue
            except Exception:
                continue

        # 2. App Paths Registry
        for rk, sk in [
            (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\Microsoft\Windows\CurrentVersion\App Paths"),
            (winreg.HKEY_CURRENT_USER, r"SOFTWARE\Microsoft\Windows\CurrentVersion\App Paths"),
            (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\WOW6432Node\Microsoft\Windows\CurrentVersion\App Paths"),
        ]:
            try:
                with winreg.OpenKey(rk, sk) as kh:
                    for i in range(winreg.QueryInfoKey(kh)[0]):
                        try:
                            ename = winreg.EnumKey(kh, i)
                            with winreg.OpenKey(kh, ename) as ah:
                                val = str(winreg.QueryValueEx(ah, "")[0]).strip().strip('"')
                                if val and os.path.exists(val):
                                    _add_app(
                                        name=ename.replace(".exe", "").replace(".EXE", ""),
                                        launch_target=val,
                                        install_loc=os.path.dirname(val),
                                        source="app_paths",
                                    )
                        except Exception:
                            continue
            except Exception:
                continue

        # 3. Start Menu + Desktop .lnk/.url shortcuts
        for base in (
            os.path.expandvars(r"%PROGRAMDATA%\Microsoft\Windows\Start Menu\Programs"),
            os.path.expandvars(r"%APPDATA%\Microsoft\Windows\Start Menu\Programs"),
            os.path.expanduser("~/Desktop"),
            os.path.expanduser("~/OneDrive/Desktop"),
        ):
            if not os.path.isdir(base):
                continue
            for root, _, files in os.walk(base):
                for fn in files:
                    if fn.lower().endswith((".lnk", ".url")):
                        full_lnk = os.path.join(root, fn)
                        _add_app(
                            name=fn.rsplit(".", 1)[0],
                            launch_target=full_lnk,
                            install_loc=root,
                            source="shortcut",
                        )

        # 4. Windows Store / UWP Apps via Get-StartApps (gives exact launchable AppIDs!)
        try:
            r = subprocess.run(
                [
                    "powershell", "-NoProfile", "-Command",
                    "Get-StartApps | ForEach-Object { \"$($_.Name)`t$($_.AppID)\" }",
                ],
                capture_output=True, text=True, timeout=8,
            )
            if r.returncode == 0 and r.stdout:
                for line in r.stdout.splitlines():
                    if "\t" in line:
                        aname, aid = line.split("\t", 1)
                        aname = aname.strip()
                        aid = aid.strip()
                        if aname and aid:
                            _add_app(
                                name=aname,
                                launch_target=f"shell:AppsFolder\\{aid}",
                                source="start_apps_uwp",
                            )
        except Exception:
            pass

        apps_list = list(apps_map.values())
        self.store.save_apps_batch(apps_list, clear_first=True)
        return apps_list

    def catalog_all_folders_and_files(self, drives: Optional[List[str]] = None) -> Dict[str, int]:
        """
        Rapidly catalogs ALL folders and ALL files (every extension: code, PDFs, zips,
        videos, images, exes, models) across user drives & App folders in batched SQLite commits.
        """
        roots = self.get_catalog_roots(drives)
        entries: List[Dict[str, Any]] = []
        total_dirs = 0
        total_files = 0
        first_flush = True
        COMMIT_SIZE = 5000

        ignore_dirs = self.config.ignore_dirs - {"program files", "program files (x86)"}
        sub_ig = self.config.ignore_subpaths

        for root in roots:
            if self._cancel_event.is_set() or not os.path.exists(root):
                continue

            if os.path.isfile(root):
                try:
                    st = os.stat(root)
                    drv = os.path.splitdrive(root)[0].replace(":", "").upper() or "C"
                    entries.append({
                        "path": root,
                        "name": os.path.basename(root),
                        "parent_dir": os.path.dirname(root),
                        "entry_type": "file",
                        "drive": drv,
                        "extension": os.path.splitext(root)[1].lower(),
                        "size_bytes": st.st_size,
                        "mtime": st.st_mtime,
                    })
                    total_files += 1
                except Exception:
                    pass
                continue

            drv = os.path.splitdrive(root)[0].replace(":", "").upper() or "C"
            # Record root folder itself
            entries.append({
                "path": root,
                "name": os.path.basename(root.rstrip("\\")) or root,
                "parent_dir": os.path.dirname(root.rstrip("\\")),
                "entry_type": "dir",
                "drive": drv,
                "extension": "",
                "size_bytes": 0,
                "mtime": 0.0,
            })
            total_dirs += 1

            for dirpath, dirnames, filenames in os.walk(root, topdown=True, followlinks=False):
                if self._cancel_event.is_set():
                    break
                # Keep catalog clean from WinSxS/node_modules/temp trash while indexing all user folders & app roots
                dirnames[:] = [
                    d for d in dirnames
                    if d.lower() not in ignore_dirs
                    and not d.startswith(".")
                    and not any(kw in os.path.join(dirpath, d).lower() for kw in sub_ig)
                ]
                for d in dirnames:
                    dp = os.path.join(dirpath, d)
                    entries.append({
                        "path": dp,
                        "name": d,
                        "parent_dir": dirpath,
                        "entry_type": "dir",
                        "drive": drv,
                        "extension": "",
                        "size_bytes": 0,
                        "mtime": 0.0,
                    })
                    total_dirs += 1

                for fn in filenames:
                    fp = os.path.join(dirpath, fn)
                    try:
                        st = os.stat(fp)
                        sz, mt = st.st_size, st.st_mtime
                    except Exception:
                        sz, mt = 0, 0.0
                    entries.append({
                        "path": fp,
                        "name": fn,
                        "parent_dir": dirpath,
                        "entry_type": "file",
                        "drive": drv,
                        "extension": os.path.splitext(fn)[1].lower(),
                        "size_bytes": sz,
                        "mtime": mt,
                    })
                    total_files += 1

                if len(entries) >= COMMIT_SIZE:
                    self.store.save_catalog_batch(entries, clear_first=first_flush, skip_dedup_fts=True)
                    first_flush = False
                    entries.clear()

        if entries or first_flush:
            self.store.save_catalog_batch(entries, clear_first=first_flush, skip_dedup_fts=True)

        return {"catalog_dirs": total_dirs, "catalog_files": total_files}

    def run_full_laptop_ingest(
        self,
        drives: Optional[List[str]] = None,
        max_files: Optional[int] = None,
        embed: bool = False,
        on_progress: Optional[Callable[[Dict[str, Any]], None]] = None,
    ) -> Dict[str, Any]:
        """
        Complete 3-Phase Laptop Ingestion:
          1) Installed Apps + AppData inventory
          2) All Folders & Files catalog across C, D, E + Program Files
          3) Full Document & Code Text Extraction into FTS5 RAG index
        """
        t0 = time.time()
        self._is_scanning = True
        self._cancel_event.clear()

        if on_progress:
            on_progress({"stage": "discovering", "message": "Indexing installed apps & AppData..."})
        apps = self.discover_installed_apps()

        if on_progress:
            on_progress({"stage": "discovering", "message": f"Cataloged {len(apps)} apps. Cataloging all folders & files..."})
        cat_stats = self.catalog_all_folders_and_files(drives=drives)

        if on_progress:
            on_progress({
                "stage": "discovering",
                "message": f"Cataloged {cat_stats['catalog_dirs']} folders & {cat_stats['catalog_files']} files. Extracting documents...",
            })

        res = self.run_indexing(
            drives=drives,
            max_files=max_files,
            embed=embed,
            on_progress=on_progress,
        )
        res["installed_apps_count"] = len(apps)
        res["catalog_dirs"] = cat_stats["catalog_dirs"]
        res["catalog_files"] = cat_stats["catalog_files"]
        res["total_elapsed_seconds"] = round(time.time() - t0, 2)
        return res

    def start_background_indexing(
        self,
        roots: Optional[List[str]] = None,
        drives: Optional[List[str]] = None,
        max_files: Optional[int] = None,
        embed: bool = False,
        on_progress: Optional[Callable[[Dict[str, Any]], None]] = None,
    ) -> bool:
        """Starts full-laptop indexing in a daemon thread so Jarvis remains fully responsive."""
        if self._is_scanning:
            return False

        def _worker():
            try:
                if roots:
                    self.run_indexing(
                        roots=roots,
                        drives=drives,
                        max_files=max_files,
                        embed=embed,
                        on_progress=on_progress,
                    )
                else:
                    self.run_full_laptop_ingest(
                        drives=drives,
                        max_files=max_files,
                        embed=embed,
                        on_progress=on_progress,
                    )
            except Exception as e:
                print(f"[Jarvis-RAG] Indexing worker error: {e}")
                self._is_scanning = False

        self._scan_thread = threading.Thread(target=_worker, daemon=True)
        self._scan_thread.start()
        return True

