""""Read-only MCP search over IntelliFile's existing local hybrid index.

The agent receives bounded snippets and root-relative paths only. Search is
BM25-only here so MCP never triggers sentence-transformers model downloads.
"""
from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

from src.core.hybrid_search import BM25Engine, HybridSearchEngine
from src.core.sensitive_barrier import is_sensitive_strict, open_checked


MAX_INDEX_BYTES = 128 * 1024 * 1024
MAX_QUERY_CHARS = 512
MAX_RESULTS = 10
MAX_SNIPPET_CHARS = 160
MAX_CANDIDATES = 200


class ReadOnlySearchError(ValueError):
    """Raised when the local read-only search contract cannot be met."""


class ReadOnlyIndexSearch:
    """Load one configured index and search only within explicitly allowed roots."""

    def __init__(self, *, index_dir: Path, roots: tuple[Path, ...]) -> None:
        self.index_dir = Path(index_dir).expanduser().resolve()
        self.roots = tuple(Path(root).expanduser().resolve() for root in roots)
        self._engine: HybridSearchEngine | None = None

    @classmethod
    def from_environment(cls) -> "ReadOnlyIndexSearch":
        index_value = os.environ.get("IFM_SEARCH_INDEX_DIR", "").strip()
        roots_value = os.environ.get("IFM_SEARCH_ROOTS", "").strip()
        if not index_value or not roots_value:
            raise ReadOnlySearchError(
                "Set IFM_SEARCH_INDEX_DIR and IFM_SEARCH_ROOTS explicitly; no default roots are assumed."
            )
        roots = tuple(Path(item).expanduser() for item in roots_value.split(os.pathsep) if item.strip())
        if not roots:
            raise ReadOnlySearchError("At least one explicit search root is required.")
        return cls(index_dir=Path(index_value), roots=roots)

    def _load(self) -> HybridSearchEngine:
        if self._engine is not None:
            return self._engine
        index_file = self.index_dir / "hybrid_index.json"
        # MCP search is never allowed to read medical content, even when the
        # desktop application has explicitly enabled its local-clinic mode.
        if is_sensitive_strict(self.index_dir):
            raise ReadOnlySearchError("Configured index directory is classified as sensitive.")
        if not index_file.is_file():
            raise ReadOnlySearchError("Configured hybrid index does not exist.")
        if index_file.stat().st_size > MAX_INDEX_BYTES:
            raise ReadOnlySearchError("Configured hybrid index exceeds the 128 MiB read limit.")
        if not self.roots:
            raise ReadOnlySearchError("No explicit search roots are configured.")
        for root in self.roots:
            if not root.is_dir() or is_sensitive_strict(root):
                raise ReadOnlySearchError("A configured search root is missing or classified as sensitive.")
        try:
            # Use the repository's checked reader; never follow a symlink for
            # the index file. Ignore semantic embeddings entirely in MCP.
            with open_checked(index_file, "rb", operation="قراءة فهرس MCP المحلي") as handle:
                raw = handle.read(MAX_INDEX_BYTES + 1)
            if len(raw) > MAX_INDEX_BYTES:
                raise ReadOnlySearchError("Configured hybrid index exceeds the 128 MiB read limit.")
            data = json.loads(raw.decode("utf-8"))
        except ReadOnlySearchError:
            raise
        except Exception as exc:
            raise ReadOnlySearchError("Configured hybrid index is unreadable or malformed.") from exc
        doc_ids = data.get("doc_ids") if isinstance(data, dict) else None
        bm25_docs = data.get("bm25_docs") if isinstance(data, dict) else None
        doc_texts = data.get("doc_texts") if isinstance(data, dict) else None
        if (
            not isinstance(doc_ids, list)
            or not isinstance(bm25_docs, list)
            or not isinstance(doc_texts, dict)
            or len(doc_ids) != len(bm25_docs)
            or len(doc_ids) > 200_000
            or not all(isinstance(item, str) and len(item) <= 4096 for item in doc_ids)
            or not all(isinstance(item, str) and len(item) <= 4000 for item in bm25_docs)
            or not all(isinstance(key, str) and isinstance(value, str) and len(value) <= 4000
                       for key, value in doc_texts.items())
        ):
            raise ReadOnlySearchError("Configured hybrid index does not match the expected bounded schema.")
        engine = HybridSearchEngine()
        engine.bm25 = BM25Engine()
        engine.bm25.add_documents(bm25_docs)
        engine._doc_ids = doc_ids
        engine._doc_texts = doc_texts
        self._engine = engine
        return engine

    def search(self, query: Any, limit: Any = 5) -> dict[str, Any]:
        if not isinstance(query, str) or not query.strip() or len(query) > MAX_QUERY_CHARS:
            raise ReadOnlySearchError("query must be a non-empty string of at most 512 characters.")
        if isinstance(limit, bool) or not isinstance(limit, int) or not 1 <= limit <= MAX_RESULTS:
            raise ReadOnlySearchError("limit must be an integer between 1 and 10.")

        engine = self._load()
        # Use the existing BM25 index only. This deliberately avoids loading or
        # downloading an embedding model from an MCP request.
        candidates = engine.bm25.search(query.strip(), top_k=MAX_CANDIDATES)
        results: list[dict[str, Any]] = []
        for doc_index, score in candidates:
            if doc_index < 0 or doc_index >= len(engine._doc_ids):
                continue
            raw_path = Path(engine._doc_ids[doc_index])
            resolved = raw_path.resolve(strict=False)
            # Check canonical scope before the sensitive barrier: its DICOM
            # header check may read four bytes, so out-of-root paths must be
            # rejected before any such probe.
            if Path(os.path.abspath(raw_path)) != resolved:
                continue
            matching_root = next((root for root in self.roots if resolved.is_relative_to(root)), None)
            if matching_root is None or not resolved.is_file():
                continue
            if is_sensitive_strict(resolved):
                continue
            text = engine._doc_texts.get(str(raw_path), "")
            if not isinstance(text, str) or not text:
                continue
            snippet = " ".join(text.split())[:MAX_SNIPPET_CHARS]
            results.append({
                "path": resolved.relative_to(matching_root).as_posix(),
                "root": self.roots.index(matching_root),
                "score": round(float(score), 6),
                "snippet": snippet,
                "snippet_truncated": len(" ".join(text.split())) > MAX_SNIPPET_CHARS,
            })
            if len(results) >= limit:
                break
        return {
            "success": True,
            "mode": "bm25_local",
            "count": len(results),
            "results": results,
            "read_only": True,
        }
"