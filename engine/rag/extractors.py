"""
Document Extractors for Jarvis RAG
Extracts text and metadata from plain text, code, PDF, and DOCX files.
"""

from __future__ import annotations
import os
import dataclasses
from typing import Optional, Dict, Any


@dataclasses.dataclass
class ExtractedDocument:
    file_path: str
    filename: str
    drive: str
    extension: str
    mtime: float
    size_bytes: int
    content: str
    page_count: int = 1
    metadata: Dict[str, Any] = dataclasses.field(default_factory=dict)


class DocumentExtractor:
    """Safe multi-format text extractor with caps against oversized datasets & corrupt PDFs."""

    MAX_CONTENT_CHARS = 60_000
    MAX_PDF_PAGES = 30
    MAX_STRUCTURED_BYTES = 512 * 1024  # 512 KB read cap for CSV/JSON/log data dumps

    @staticmethod
    def extract(file_path: str, max_size_bytes: int = 6 * 1024 * 1024) -> Optional[ExtractedDocument]:
        """
        Extract text from file. Returns ExtractedDocument or None if unreadable/unsupported.
        """
        if not os.path.exists(file_path) or not os.path.isfile(file_path):
            return None

        try:
            stat = os.stat(file_path)
            size = stat.st_size
            mtime = stat.st_mtime

            if size == 0 or size > max_size_bytes:
                return None

            # Skip Windows cloud/phone-link unhydrated placeholders (prevents hanging on Phone Link / OneDrive remote fetches)
            attrs = getattr(stat, "st_file_attributes", 0)
            if attrs & (0x00001000 | 0x00040000 | 0x00400000):
                return None

            filename = os.path.basename(file_path)
            _, ext = os.path.splitext(filename)
            ext = ext.lower()
            drive = os.path.splitdrive(file_path)[0].replace(":", "").upper() or "C"

            if ext in {".pdf"}:
                doc = DocumentExtractor._extract_pdf(file_path, filename, drive, ext, mtime, size)
            elif ext in {".docx"}:
                doc = DocumentExtractor._extract_docx(file_path, filename, drive, ext, mtime, size)
            elif ext in {".ipynb"}:
                doc = DocumentExtractor._extract_ipynb(file_path, filename, drive, ext, mtime, size)
            elif ext in {".pptx"}:
                doc = DocumentExtractor._extract_pptx(file_path, filename, drive, ext, mtime, size)
            elif ext in {".xlsx"}:
                doc = DocumentExtractor._extract_xlsx(file_path, filename, drive, ext, mtime, size)
            else:
                doc = DocumentExtractor._extract_text(file_path, filename, drive, ext, mtime, size)

            if doc:
                # Strip unpaired UTF-16 surrogates so SQLite UTF-8 binding never fails
                clean_txt = doc.content.encode("utf-8", errors="replace").decode("utf-8", errors="replace")
                if len(clean_txt) > DocumentExtractor.MAX_CONTENT_CHARS:
                    clean_txt = clean_txt[: DocumentExtractor.MAX_CONTENT_CHARS]
                doc.content = clean_txt
            return doc

        except Exception:
            # Skip unreadable or locked files safely
            return None

    @staticmethod
    def _extract_text(file_path: str, filename: str, drive: str, ext: str, mtime: float, size: int) -> Optional[ExtractedDocument]:
        """Extract plain text/code files with bounded read for giant logs/CSVs."""
        encodings = ["utf-8", "utf-8-sig", "latin-1", "cp1252"]
        content = None
        read_limit = DocumentExtractor.MAX_STRUCTURED_BYTES if ext in {".csv", ".tsv", ".json", ".sql", ".xml", ".log"} else DocumentExtractor.MAX_CONTENT_CHARS * 2

        for enc in encodings:
            try:
                with open(file_path, "r", encoding=enc, errors="replace") as f:
                    content = f.read(read_limit)
                break
            except Exception:
                continue

        if not content or not content.strip():
            return None

        return ExtractedDocument(
            file_path=file_path,
            filename=filename,
            drive=drive,
            extension=ext,
            mtime=mtime,
            size_bytes=size,
            content=content,
            page_count=1,
            metadata={"format": "text"},
        )

    @staticmethod
    def _extract_pdf(file_path: str, filename: str, drive: str, ext: str, mtime: float, size: int) -> Optional[ExtractedDocument]:
        """Extract text from PDF using pypdf (capped at MAX_PDF_PAGES for fast indexing)."""
        try:
            from pypdf import PdfReader
            reader = PdfReader(file_path)
            num_pages = len(reader.pages)
            pages_text = []

            for idx, page in enumerate(reader.pages[: DocumentExtractor.MAX_PDF_PAGES]):
                try:
                    text = page.extract_text()
                    if text and text.strip():
                        pages_text.append(f"--- [Page {idx + 1}] ---\n{text.strip()}")
                except Exception:
                    continue

            full_text = "\n\n".join(pages_text)
            if not full_text.strip():
                return None

            return ExtractedDocument(
                file_path=file_path,
                filename=filename,
                drive=drive,
                extension=ext,
                mtime=mtime,
                size_bytes=size,
                content=full_text,
                page_count=num_pages,
                metadata={"format": "pdf", "page_count": num_pages},
            )
        except Exception:
            return None

    @staticmethod
    def _extract_docx(file_path: str, filename: str, drive: str, ext: str, mtime: float, size: int) -> Optional[ExtractedDocument]:
        """Extract text from DOCX using python-docx."""
        try:
            import docx
            doc = docx.Document(file_path)
            paragraphs = []

            for p in doc.paragraphs:
                txt = p.text.strip()
                if txt:
                    paragraphs.append(txt)

            # Also extract tables
            for table in doc.tables:
                for row in table.rows:
                    row_data = [cell.text.strip() for cell in row.cells if cell.text.strip()]
                    if row_data:
                        paragraphs.append(" | ".join(row_data))

            full_text = "\n\n".join(paragraphs)
            if not full_text.strip():
                return None

            return ExtractedDocument(
                file_path=file_path,
                filename=filename,
                drive=drive,
                extension=ext,
                mtime=mtime,
                size_bytes=size,
                content=full_text,
                page_count=1,
                metadata={"format": "docx", "paragraphs_count": len(paragraphs)},
            )
        except Exception:
            return None

    @staticmethod
    def _extract_ipynb(file_path: str, filename: str, drive: str, ext: str, mtime: float, size: int) -> Optional[ExtractedDocument]:
        """Extract markdown and code cells from Jupyter Notebook (.ipynb)."""
        try:
            import json
            with open(file_path, "r", encoding="utf-8", errors="replace") as f:
                nb = json.load(f)
            cells = nb.get("cells", [])
            parts = []
            for i, cell in enumerate(cells, 1):
                ctype = cell.get("cell_type", "code")
                src = "".join(cell.get("source", [])).strip()
                if src:
                    parts.append(f"[{ctype.upper()} CELL {i}]\n{src}")
            content = "\n\n".join(parts)
            if not content.strip():
                return None
            return ExtractedDocument(
                file_path=file_path,
                filename=filename,
                drive=drive,
                extension=ext,
                mtime=mtime,
                size_bytes=size,
                content=content,
                page_count=len(cells) or 1,
                metadata={"format": "ipynb", "cells": len(cells)},
            )
        except Exception:
            return None

    @staticmethod
    def _extract_pptx(file_path: str, filename: str, drive: str, ext: str, mtime: float, size: int) -> Optional[ExtractedDocument]:
        """Extract slide text from PowerPoint (.pptx) using stdlib zipfile + XML."""
        try:
            import zipfile
            import xml.etree.ElementTree as ET

            slides_text = []
            with zipfile.ZipFile(file_path, "r") as zf:
                slide_files = sorted(
                    n for n in zf.namelist()
                    if n.startswith("ppt/slides/slide") and n.endswith(".xml")
                )
                for idx, sf in enumerate(slide_files, 1):
                    root = ET.fromstring(zf.read(sf))
                    texts = [el.text.strip() for el in root.iter() if el.tag.endswith("}t") and el.text and el.text.strip()]
                    if texts:
                        slides_text.append(f"--- [Slide {idx}] ---\n" + " ".join(texts))
            full_text = "\n\n".join(slides_text)
            if not full_text.strip():
                return None
            return ExtractedDocument(
                file_path=file_path,
                filename=filename,
                drive=drive,
                extension=ext,
                mtime=mtime,
                size_bytes=size,
                content=full_text,
                page_count=len(slides_text) or 1,
                metadata={"format": "pptx", "slides": len(slides_text)},
            )
        except Exception:
            return None

    @staticmethod
    def _extract_xlsx(file_path: str, filename: str, drive: str, ext: str, mtime: float, size: int) -> Optional[ExtractedDocument]:
        """Extract shared strings & cell text from Excel (.xlsx) cleanly offline."""
        try:
            import zipfile
            import xml.etree.ElementTree as ET

            texts = []
            with zipfile.ZipFile(file_path, "r") as zf:
                if "xl/sharedStrings.xml" in zf.namelist():
                    root = ET.fromstring(zf.read("xl/sharedStrings.xml"))
                    for el in root.iter():
                        if el.tag.endswith("}t") and el.text and el.text.strip():
                            texts.append(el.text.strip())
            content = " | ".join(texts[:5000])
            if not content.strip():
                return None
            return ExtractedDocument(
                file_path=file_path,
                filename=filename,
                drive=drive,
                extension=ext,
                mtime=mtime,
                size_bytes=size,
                content=content,
                page_count=1,
                metadata={"format": "xlsx"},
            )
        except Exception:
            return None

