"""
Text Chunker for Jarvis RAG
Splits extracted document text into semantically coherent overlapping chunks.
"""

from __future__ import annotations
import dataclasses
from typing import List, Dict, Any


@dataclasses.dataclass
class TextChunk:
    file_path: str
    chunk_index: int
    content: str
    char_start: int
    char_end: int
    metadata: Dict[str, Any] = dataclasses.field(default_factory=dict)


class TextChunker:
    """Sliding-window chunker with boundary preservation."""

    def __init__(self, chunk_size: int = 800, chunk_overlap: int = 150):
        self.chunk_size = chunk_size
        self.chunk_overlap = chunk_overlap

    def chunk_document(self, file_path: str, content: str, base_metadata: Dict[str, Any] | None = None) -> List[TextChunk]:
        """Split content into overlapping TextChunks."""
        if not content or not content.strip():
            return []

        base_meta = base_metadata.copy() if base_metadata else {}
        text = content.strip()
        total_len = len(text)

        if total_len <= self.chunk_size:
            return [
                TextChunk(
                    file_path=file_path,
                    chunk_index=0,
                    content=text,
                    char_start=0,
                    char_end=total_len,
                    metadata=base_meta,
                )
            ]

        chunks: List[TextChunk] = []
        start = 0
        chunk_idx = 0

        while start < total_len:
            end = min(start + self.chunk_size, total_len)

            # Try finding a natural break near the end if not at the very end
            if end < total_len:
                break_point = self._find_break_point(text, start, end)
                if break_point > start:
                    end = break_point

            chunk_text = text[start:end].strip()
            if chunk_text:
                chunks.append(
                    TextChunk(
                        file_path=file_path,
                        chunk_index=chunk_idx,
                        content=chunk_text,
                        char_start=start,
                        char_end=end,
                        metadata=base_meta,
                    )
                )
                chunk_idx += 1

            if end >= total_len:
                break

            # Slide window forward with overlap
            next_start = end - self.chunk_overlap
            if next_start <= start:
                next_start = start + max(1, self.chunk_size // 2)
            start = next_start

        return chunks

    def _find_break_point(self, text: str, start: int, end: int) -> int:
        """Find the best split point (paragraph > line > sentence > space) near end."""
        search_window = text[max(start, end - 120):end]

        # 1. Paragraph boundary (\n\n)
        p_idx = search_window.rfind("\n\n")
        if p_idx != -1:
            return max(start, end - 120) + p_idx + 2

        # 2. Line boundary (\n)
        n_idx = search_window.rfind("\n")
        if n_idx != -1:
            return max(start, end - 120) + n_idx + 1

        # 3. Sentence boundary (. , ? , !)
        for sep in [". ", "? ", "! "]:
            s_idx = search_window.rfind(sep)
            if s_idx != -1:
                return max(start, end - 120) + s_idx + len(sep)

        # 4. Word boundary (space)
        space_idx = search_window.rfind(" ")
        if space_idx != -1:
            return max(start, end - 120) + space_idx + 1

        return end

