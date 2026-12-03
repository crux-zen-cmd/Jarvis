"""
Unit and Integration Tests for Jarvis RAG and Multi-Directory Scanner
Tests document extractors, text chunker, SQLite FTS5/Vector store, scanner exclusions,
and high-level RAG query workflow.
"""

import os
import shutil
import tempfile
import time
import pytest

from engine.rag.config import RAGConfig
from engine.rag.extractors import DocumentExtractor
from engine.rag.chunker import TextChunker
from engine.rag.store import RAGStore
from engine.rag.embeddings import EmbeddingEngine
from engine.rag.scanner import MultiDirectoryScanner
from engine.rag.engine import JarvisRAG
from engine.actions.registry import DEFAULT_REGISTRY


@pytest.fixture
def temp_rag_env():
    """Create a temporary sandbox for RAG database and test documents."""
    temp_dir = tempfile.mkdtemp(prefix="jarvis_rag_test_")
    db_path = os.path.join(temp_dir, "test_rag.db")
    docs_dir = os.path.join(temp_dir, "docs")
    os.makedirs(docs_dir, exist_ok=True)

    config = RAGConfig(
        db_path=db_path,
        chunk_size=200,
        chunk_overlap=50,
        batch_embed_size=5,
    )

    store = RAGStore(db_path)
    # Test embedding engine with no network call requirement (offline mode tested)
    embeddings = EmbeddingEngine(api_key="dummy_key_for_test")

    yield {
        "temp_dir": temp_dir,
        "db_path": db_path,
        "docs_dir": docs_dir,
        "config": config,
        "store": store,
        "embeddings": embeddings,
    }

    # Cleanup
    shutil.rmtree(temp_dir, ignore_errors=True)


def test_document_extractor(temp_rag_env):
    docs_dir = temp_rag_env["docs_dir"]

    # 1. Plain text file
    txt_file = os.path.join(docs_dir, "notes.txt")
    with open(txt_file, "w", encoding="utf-8") as f:
        f.write("Project Jarvis is an advanced PC assistant built with Python.")

    doc = DocumentExtractor.extract(txt_file)
    assert doc is not None
    assert doc.filename == "notes.txt"
    assert "Project Jarvis" in doc.content
    assert doc.extension == ".txt"

    # 2. Markdown file
    md_file = os.path.join(docs_dir, "README.md")
    with open(md_file, "w", encoding="utf-8") as f:
        f.write("# Architecture\nJarvis supports multi-directory scanning across C, D, E.")

    doc_md = DocumentExtractor.extract(md_file)
    assert doc_md is not None
    assert doc_md.extension == ".md"
    assert "Architecture" in doc_md.content


def test_text_chunker():
    chunker = TextChunker(chunk_size=100, chunk_overlap=20)
    sample_text = (
        "Paragraph 1: Jarvis is an AI assistant.\n\n"
        "Paragraph 2: It can read screens, send WhatsApp messages, and query documents.\n\n"
        "Paragraph 3: It indexes disks C, D, and E for fast retrieval."
    )
    chunks = chunker.chunk_document("test.txt", sample_text)
    assert len(chunks) >= 2
    assert all(c.file_path == "test.txt" for c in chunks)
    assert any("Jarvis is an AI" in c.content for c in chunks)
    assert any("indexes disks C, D, and E" in c.content for c in chunks)


def test_store_fts_and_vector(temp_rag_env):
    store = temp_rag_env["store"]
    chunker = TextChunker(chunk_size=150, chunk_overlap=30)

    # Save a document
    file_path = "E:\\Projects\\ai\\neural.py"
    content = "import torch\ndef train_model():\n    print('Training neural network on GPU for Jarvis')\n"
    chunks = chunker.chunk_document(file_path, content)

    chunk_ids = store.save_file_and_chunks(
        file_path=file_path,
        drive="E",
        mtime=time.time(),
        size=len(content),
        chunks=chunks,
    )
    assert len(chunk_ids) > 0

    # Test FTS5 search
    hits = store.search_fts("neural network", top_k=5)
    assert len(hits) > 0
    assert hits[0]["file_path"] == file_path
    assert "Training neural network" in hits[0]["content"]

    # Test dummy vector similarity
    # 3072 dim vector
    import numpy as np
    dummy_vec = [0.1] * 3072
    store.save_embeddings(chunk_ids, [dummy_vec] * len(chunk_ids), "test-embed")

    vec_hits = store.search_vector(dummy_vec, top_k=5)
    assert len(vec_hits) > 0
    assert vec_hits[0]["file_path"] == file_path

    # Test Hybrid search
    hybrid_hits = store.search_hybrid("neural network", query_vector=dummy_vec, top_k=5)
    assert len(hybrid_hits) > 0
    assert hybrid_hits[0]["file_path"] == file_path

    # Test stats
    stats = store.get_stats()
    assert stats["total_files"] == 1
    assert stats["total_chunks"] == len(chunks)
    assert stats["drive_breakdown"]["E"] == 1


def test_multi_directory_scanner(temp_rag_env):
    docs_dir = temp_rag_env["docs_dir"]
    store = temp_rag_env["store"]
    config = temp_rag_env["config"]
    embeddings = temp_rag_env["embeddings"]

    # Create dummy files
    f1 = os.path.join(docs_dir, "doc1.txt")
    with open(f1, "w", encoding="utf-8") as f:
        f.write("Important invoice details for client Alpha.")

    f2 = os.path.join(docs_dir, "doc2.py")
    with open(f2, "w", encoding="utf-8") as f:
        f.write("def calculate_tax():\n    return 0.18\n")

    # Create a subfolder that should be ignored (.git or node_modules)
    ignored_dir = os.path.join(docs_dir, "node_modules", "package")
    os.makedirs(ignored_dir, exist_ok=True)
    ignored_file = os.path.join(ignored_dir, "bundle.js")
    with open(ignored_file, "w", encoding="utf-8") as f:
        f.write("console.log('ignored');")

    scanner = MultiDirectoryScanner(store=store, embeddings=embeddings, config=config)

    # Discover files
    discovered = scanner.discover_files([docs_dir])
    assert f1 in discovered
    assert f2 in discovered
    assert ignored_file not in discovered, "node_modules should be ignored"

    # Index files
    res = scanner.run_indexing(roots=[docs_dir], embed=False)
    assert res["status"] == "completed"
    assert res["files_processed"] == 2

    # Verify search
    search_hits = store.search_fts("invoice client Alpha")
    assert len(search_hits) > 0
    assert search_hits[0]["file_path"] == f1


def test_action_registry_tools():
    scan_tool = DEFAULT_REGISTRY.get("scan_drives_rag")
    query_tool = DEFAULT_REGISTRY.get("query_knowledge_base")

    assert scan_tool is not None
    assert query_tool is not None

    schema_scan = scan_tool.to_schema()
    assert schema_scan["name"] == "scan_drives_rag"

    schema_query = query_tool.to_schema()
    assert schema_query["name"] == "query_knowledge_base"

