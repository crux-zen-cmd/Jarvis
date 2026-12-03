"""
Embedding Engine for Jarvis RAG
Generates dense vector embeddings using Google GenAI (Gemini) with batching and error recovery.
"""

from __future__ import annotations
import os
import time
from typing import List, Optional
from dotenv import load_dotenv

load_dotenv()


class EmbeddingEngine:
    """Manages dense vector generation via Gemini API."""

    def __init__(self, model_name: str = "gemini-embedding-001", api_key: Optional[str] = None):
        self.model_name = model_name
        self.api_key = api_key or os.getenv("GEMINI_API_KEY")
        self._client = None
        self._init_client()

    def _init_client(self):
        if not self.api_key:
            return
        try:
            from google import genai
            self._client = genai.Client(api_key=self.api_key)
        except Exception as e:
            print(f"[Jarvis-RAG] Warning: Could not initialize Gemini embedding client: {e}")
            self._client = None

    @property
    def is_available(self) -> bool:
        return self._client is not None

    def embed_texts(self, texts: List[str], batch_size: int = 20) -> List[Optional[List[float]]]:
        """
        Embed a list of text strings in batches.
        Returns list of vector float lists (or None for failures).
        """
        if not texts or not self.is_available:
            return [None] * len(texts)

        results: List[Optional[List[float]]] = []

        for i in range(0, len(texts), batch_size):
            batch = texts[i : i + batch_size]
            # Replace empty or pure whitespace entries with placeholder to keep batch alignment
            clean_batch = [t if (t and t.strip()) else "empty" for t in batch]

            batch_embeddings = self._embed_batch_with_retry(clean_batch)
            results.extend(batch_embeddings)

        return results

    def _embed_batch_with_retry(self, batch: List[str], max_retries: int = 3) -> List[Optional[List[float]]]:
        for attempt in range(max_retries):
            try:
                resp = self._client.models.embed_content(
                    model=self.model_name,
                    contents=batch,
                )
                if hasattr(resp, "embeddings") and resp.embeddings:
                    return [list(e.values) if hasattr(e, "values") else None for e in resp.embeddings]
                return [None] * len(batch)
            except Exception as e:
                # If rate limited or transient network hiccup, back off
                if attempt < max_retries - 1:
                    time.sleep(1.5 * (attempt + 1))
                else:
                    print(f"[Jarvis-RAG] Embedding batch failed: {e}")
                    return [None] * len(batch)
        return [None] * len(batch)

    def embed_query(self, query: str) -> Optional[List[float]]:
        """Embed a single search query."""
        if not query or not query.strip() or not self.is_available:
            return None
        res = self.embed_texts([query.strip()], batch_size=1)
        return res[0] if res else None

