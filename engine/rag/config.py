"""
Jarvis Multi-Directory Scanner and RAG Configuration
Defines indexing targets, exclusion rules, chunking thresholds, and storage paths.
"""

from __future__ import annotations
import os
import dataclasses
from typing import Set, List

PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
DEFAULT_DATA_DIR = os.path.join(PROJECT_ROOT, "data")
DEFAULT_RAG_DB = os.path.join(DEFAULT_DATA_DIR, "jarvis_rag.db")


# Extensions categorized by file type
TEXT_EXTENSIONS: Set[str] = {
    ".txt", ".md", ".markdown", ".rst", ".log", ".tex", ".org",
}

DOCUMENT_EXTENSIONS: Set[str] = {
    ".pdf", ".docx", ".pptx", ".xlsx",
}

STRUCTURED_EXTENSIONS: Set[str] = {
    ".json", ".yaml", ".yml", ".csv", ".tsv", ".xml", ".sql", ".ini", ".cfg", ".toml", ".properties",
}

CODE_EXTENSIONS: Set[str] = {
    ".py", ".ipynb", ".js", ".ts", ".jsx", ".tsx", ".html", ".css", ".scss",
    ".java", ".kt", ".kts", ".gradle", ".dart", ".cpp", ".c", ".h", ".hpp", ".cs", ".go", ".rs",
    ".bat", ".ps1", ".sh", ".cmd", ".vbs",
}

SUPPORTED_EXTENSIONS: Set[str] = (
    TEXT_EXTENSIONS | DOCUMENT_EXTENSIONS | STRUCTURED_EXTENSIONS | CODE_EXTENSIONS
)

# Directories to always ignore (system, huge build caches, games, binaries, temp)
IGNORE_DIRECTORY_NAMES: Set[str] = {
    # System & Windows
    "windows", "$recycle.bin", "system volume information", "recovery",
    "perflogs", "msocache", "config.msi", "program files", "program files (x86)",
    "programdata", "inetpub", "360sandbox",
    # Dev & Build Caches
    ".git", ".svn", ".hg", "node_modules", "__pycache__", ".pytest_cache",
    ".mypy_cache", ".venv", "venv", "env", ".tox", ".idea", ".vscode",
    "dist", "build", "target", "bin", "obj", ".gradle", ".m2", ".cache",
    ".npm", ".nuget", ".turbo", "out",
    # Large Media / Game Libraries (user can still scan custom folders inside if desired)
    "steam", "steam games", "steamlibrary", "steamtools", "riot games",
    "blackmagic_fairlight_sound_library_windows", "davinci resolve",
    # Browser / OS AppData / Remote Phone Mounts
    "package cache", "assembly", "crossdevice",
}

# Subpaths inside AppData to explicitly ignore
IGNORE_SUBPATH_KEYWORDS: List[str] = [
    r"\appdata\local\temp",
    r"\appdata\local\microsoft",
    r"\appdata\local\packages",
    r"\appdata\local\google\chrome",
    r"\appdata\local\bravesoftware",
    r"\appdata\local\edge",
    r"\appdata\roaming\microsoft",
    r"\appdata\roaming\npm-cache",
]


@dataclasses.dataclass
class RAGConfig:
    db_path: str = DEFAULT_RAG_DB
    default_drives: List[str] = dataclasses.field(default_factory=lambda: ["C", "D", "E"])
    supported_extensions: Set[str] = dataclasses.field(default_factory=lambda: SUPPORTED_EXTENSIONS)
    ignore_dirs: Set[str] = dataclasses.field(default_factory=lambda: IGNORE_DIRECTORY_NAMES)
    ignore_subpaths: List[str] = dataclasses.field(default_factory=lambda: IGNORE_SUBPATH_KEYWORDS)
    max_file_size_bytes: int = 6 * 1024 * 1024  # 6 MB limit per file
    chunk_size: int = 800  # characters
    chunk_overlap: int = 150  # characters
    embedding_model: str = "gemini-embedding-001"
    embedding_dim: int = 3072
    batch_embed_size: int = 25
    max_search_results: int = 5
    similarity_threshold: float = 0.45


DEFAULT_RAG_CONFIG = RAGConfig()

