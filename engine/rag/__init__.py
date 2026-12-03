"""
Jarvis RAG (Retrieval-Augmented Generation) & Multi-Directory Scanner Package
"""

from .config import RAGConfig, DEFAULT_RAG_CONFIG
from .extractors import DocumentExtractor, ExtractedDocument
from .chunker import TextChunker, TextChunk
from .store import RAGStore
from .embeddings import EmbeddingEngine
from .scanner import MultiDirectoryScanner
from .watcher import RAGFileWatcher, RAGChangeHandler
from .engine import JarvisRAG, rag_engine

__all__ = [
    "RAGConfig",
    "DEFAULT_RAG_CONFIG",
    "DocumentExtractor",
    "ExtractedDocument",
    "TextChunker",
    "TextChunk",
    "RAGStore",
    "EmbeddingEngine",
    "MultiDirectoryScanner",
    "RAGFileWatcher",
    "RAGChangeHandler",
    "JarvisRAG",
    "rag_engine",
]

