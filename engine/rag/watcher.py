"""
Jarvis Real-Time Continuous File Watcher
Watches user folders across C, D, E and automatically updates the RAG index
whenever documents, notes, or code files are created, modified, or deleted.
"""

from __future__ import annotations
import os
import time
import threading
from typing import List, Optional, Set
from watchdog.observers import Observer
from watchdog.events import FileSystemEventHandler, FileModifiedEvent, FileCreatedEvent, FileDeletedEvent

from .config import RAGConfig, DEFAULT_RAG_CONFIG
from .store import RAGStore
from .extractors import DocumentExtractor
from .chunker import TextChunker
from .embeddings import EmbeddingEngine


class RAGChangeHandler(FileSystemEventHandler):
    """Handles real-time file create, modify, and delete events."""

    def __init__(
        self,
        store: RAGStore,
        embeddings: EmbeddingEngine,
        config: RAGConfig,
        debounce_seconds: float = 2.0,
    ):
        super().__init__()
        self.store = store
        self.embeddings = embeddings
        self.config = config
        self.chunker = TextChunker(config.chunk_size, config.chunk_overlap)
        self.debounce_seconds = debounce_seconds

        self._pending_files: dict[str, float] = {}
        self._lock = threading.Lock()
        self._worker_running = True
        self._worker_thread = threading.Thread(target=self._process_queue, daemon=True)
        self._worker_thread.start()

    def _should_process(self, path: str) -> bool:
        if not path or not os.path.isfile(path):
            return False

        lower_path = path.lower()
        # Check ignored folders
        for ignored in self.config.ignore_dirs:
            if f"\\{ignored}\\" in lower_path or lower_path.endswith(f"\\{ignored}"):
                return False

        for sub in self.config.ignore_subpaths:
            if sub in lower_path:
                return False

        _, ext = os.path.splitext(lower_path)
        return ext in self.config.supported_extensions

    def on_created(self, event):
        if not event.is_directory and self._should_process(event.src_path):
            with self._lock:
                self._pending_files[event.src_path] = time.time()

    def on_modified(self, event):
        if not event.is_directory and self._should_process(event.src_path):
            with self._lock:
                self._pending_files[event.src_path] = time.time()

    def on_deleted(self, event):
        if not event.is_directory:
            fpath = event.src_path
            with self._lock:
                self._pending_files.pop(fpath, None)
            try:
                self.store.delete_file(fpath)
                print(f"[Jarvis-RAG-Watcher] Pruned deleted file: {os.path.basename(fpath)}")
            except Exception:
                pass

    def _process_queue(self):
        """Background thread that processes files after debounce interval."""
        while self._worker_running:
            time.sleep(1.0)
            now = time.time()
            ready_files = []

            with self._lock:
                for path, timestamp in list(self._pending_files.items()):
                    if now - timestamp >= self.debounce_seconds:
                        ready_files.append(path)
                        del self._pending_files[path]

            for path in ready_files:
                self._index_single_file(path)

    def _index_single_file(self, file_path: str):
        if not os.path.exists(file_path):
            return

        try:
            doc = DocumentExtractor.extract(file_path, max_size_bytes=self.config.max_file_size_bytes)
            if not doc:
                return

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
                chunk_ids = self.store.save_file_and_chunks(
                    file_path=file_path,
                    drive=doc.drive,
                    mtime=doc.mtime,
                    size=doc.size_bytes,
                    chunks=chunks,
                )

                if self.embeddings.is_available:
                    texts = [c.content for c in chunks]
                    vectors = self.embeddings.embed_texts(texts, batch_size=len(texts))
                    self.store.save_embeddings(
                        chunk_ids=chunk_ids,
                        embeddings=vectors,
                        model_name=self.config.embedding_model,
                    )

                print(f"[Jarvis-RAG-Watcher] Auto-indexed '{doc.filename}' ({len(chunks)} chunks)")
        except Exception as e:
            print(f"[Jarvis-RAG-Watcher] Error auto-indexing {file_path}: {e}")

    def stop(self):
        self._worker_running = False


class RAGFileWatcher:
    """Manages real-time directory watchers."""

    def __init__(self, store: RAGStore, embeddings: EmbeddingEngine, config: Optional[RAGConfig] = None):
        self.store = store
        self.embeddings = embeddings
        self.config = config or DEFAULT_RAG_CONFIG
        self.handler = RAGChangeHandler(self.store, self.embeddings, self.config)
        self.observer: Optional[Observer] = None
        self._watched_paths: Set[str] = set()

    def start(self, watch_paths: List[str]):
        """Starts monitoring the provided folders for continuous auto-indexing."""
        if self.observer and self.observer.is_alive():
            return

        self.observer = Observer()
        for p in watch_paths:
            if os.path.exists(p) and os.path.isdir(p):
                try:
                    self.observer.schedule(self.handler, path=p, recursive=True)
                    self._watched_paths.add(p)
                except Exception as e:
                    print(f"[Jarvis-RAG-Watcher] Could not watch {p}: {e}")

        if self._watched_paths:
            self.observer.daemon = True
            self.observer.start()
            print(f"[Jarvis-RAG-Watcher] Continuous watcher active on: {list(self._watched_paths)}")

    def stop(self):
        if self.observer:
            try:
                self.observer.stop()
                self.observer.join(timeout=2.0)
            except Exception:
                pass
        self.handler.stop()
        self._watched_paths.clear()

    @property
    def is_active(self) -> bool:
        return self.observer is not None and self.observer.is_alive()

    @property
    def watched_paths(self) -> List[str]:
        return list(self._watched_paths)

