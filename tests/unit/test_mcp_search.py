"""Negative and contract tests for the bounded read-only MCP search surface."""
import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from src.mcp_server import search as search_module
from src.mcp_server.feedback import FeedbackStore
from src.mcp_server.search import ReadOnlyIndexSearch, ReadOnlySearchError
from src.mcp_server.server import IntelliFileMcpServer


def _write_index(index_dir: Path, ids: list[str], texts: dict[str, str]) -> None:
    payload = {
        "doc_ids": ids,
        "doc_texts": texts,
        "bm25_docs": [texts.get(doc_id, "") for doc_id in ids],
        "embeddings": {"unused": "must not be loaded"},
    }
    (index_dir / "hybrid_index.json").write_text(json.dumps(payload), encoding="utf-8")


def test_search_returns_bounded_relative_snippets_and_skips_sensitive(tmp_path):
    root = tmp_path / "public"
    root.mkdir()
    note = root / "notes.txt"
    note.write_text("synthetic fixture", encoding="utf-8")
    patient_dir = root / "patients"
    patient_dir.mkdir()
    patient_file = patient_dir / "case.txt"
    patient_file.write_text("synthetic blocked fixture", encoding="utf-8")

    index = tmp_path / "index"
    index.mkdir()
    texts = {
        str(note): "fracture " + ("ordinary text " * 30),
        str(patient_file): "fracture patient secret",
    }
    _write_index(index, [str(note), str(patient_file)], texts)
    service = ReadOnlyIndexSearch(index_dir=index, roots=(root,))

    result = service.search("fracture", 5)
    assert result["success"] and result["read_only"]
    assert result["mode"] == "bm25_local"
    assert result["count"] == 1
    item = result["results"][0]
    assert item["path"] == "notes.txt"
    assert str(root) not in item["path"]
    assert len(item["snippet"]) <= search_module.MAX_SNIPPET_CHARS
    assert item["snippet_truncated"] is True


def test_search_rejects_symlink_escape(tmp_path):
    root = tmp_path / "public"
    root.mkdir()
    index = tmp_path / "index"
    index.mkdir()
    outside = tmp_path / "outside.txt"
    outside.write_text("fracture outside root", encoding="utf-8")
    link = root / "linked.txt"
    try:
        link.symlink_to(outside)
    except (OSError, NotImplementedError):
        pytest.skip("symlinks unavailable")
    _write_index(index, [str(link)], {str(link): "fracture"})
    service = ReadOnlyIndexSearch(index_dir=index, roots=(root,))
    assert service.search("fracture")["results"] == []


@pytest.mark.parametrize("query,limit", [
    ("", 5),
    ("x" * (search_module.MAX_QUERY_CHARS + 1), 5),
    ("fracture", 0),
    ("fracture", 11),
    ("fracture", True),
    (["fracture"], 5),
])
def test_search_rejects_invalid_query_and_limits(tmp_path, query, limit):
    root = tmp_path / "public"
    root.mkdir()
    index = tmp_path / "index"
    index.mkdir()
    _write_index(index, [], {})
    service = ReadOnlyIndexSearch(index_dir=index, roots=(root,))
    with pytest.raises(ReadOnlySearchError):
        service.search(query, limit)


def test_search_requires_explicit_index_and_roots(monkeypatch):
    monkeypatch.delenv("IFM_SEARCH_INDEX_DIR", raising=False)
    monkeypatch.delenv("IFM_SEARCH_ROOTS", raising=False)
    with pytest.raises(ReadOnlySearchError, match="explicitly"):
        ReadOnlyIndexSearch.from_environment()


def test_search_rejects_sensitive_root(tmp_path):
    index = tmp_path / "index"
    index.mkdir()
    _write_index(index, [], {})
    sensitive_root = tmp_path / "patients"
    sensitive_root.mkdir()
    service = ReadOnlyIndexSearch(index_dir=index, roots=(sensitive_root,))
    with pytest.raises(ReadOnlySearchError, match="sensitive"):
        service.search("fracture")


def test_search_rejects_oversized_index(tmp_path, monkeypatch):
    root = tmp_path / "public"
    root.mkdir()
    index = tmp_path / "index"
    index.mkdir()
    _write_index(index, [], {})
    monkeypatch.setattr(search_module, "MAX_INDEX_BYTES", 1)
    service = ReadOnlyIndexSearch(index_dir=index, roots=(root,))
    with pytest.raises(ReadOnlySearchError, match="128 MiB"):
        service.search("fracture")


def test_search_loads_bm25_without_semantic_embeddings(tmp_path, monkeypatch):
    root = tmp_path / "public"
    root.mkdir()
    note = root / "notes.txt"
    note.write_text("synthetic file", encoding="utf-8")
    index = tmp_path / "index"
    index.mkdir()
    _write_index(index, [str(note)], {str(note): "fracture " + ("safe context " * 20)})
    monkeypatch.setattr(search_module, "HybridSearchEngine", lambda: SimpleNamespace())
    service = ReadOnlyIndexSearch(index_dir=index, roots=(root,))

    result = service.search("fracture")
    assert result["count"] == 1
    assert result["results"][0]["path"] == "notes.txt"
    assert not hasattr(service._engine, "semantic")


def test_search_rejects_symlinked_index_file(tmp_path):
    root = tmp_path / "public"
    root.mkdir()
    index = tmp_path / "index"
    index.mkdir()
    outside = tmp_path / "outside-index.json"
    outside.write_text('{"doc_ids":[],"doc_texts":{},"bm25_docs":[]}', encoding="utf-8")
    try:
        (index / "hybrid_index.json").symlink_to(outside)
    except (OSError, NotImplementedError):
        pytest.skip("symlinks unavailable")
    service = ReadOnlyIndexSearch(index_dir=index, roots=(root,))
    with pytest.raises(ReadOnlySearchError):
        service.search("fracture")


def test_mcp_tool_is_read_only_and_does_not_persist_query(tmp_path, monkeypatch):
    server = IntelliFileMcpServer(store=FeedbackStore(tmp_path / "prefs.db"))

    class FakeService:
        def search(self, query, limit):
            return {
                "success": True, "mode": "bm25_local", "count": 0,
                "results": [], "read_only": True,
            }

    monkeypatch.setattr(
        "src.mcp_server.server.ReadOnlyIndexSearch.from_environment",
        lambda: FakeService(),
    )
    response = server.handle_request({
        "jsonrpc": "2.0", "id": 2, "method": "tools/call",
        "params": {"name": "search_index", "arguments": {"query": "fracture"}},
    })
    assert response["result"]["structuredContent"]["read_only"] is True
    assert "_meta" not in response["result"]
    assert server.store._conn.execute("SELECT COUNT(*) FROM feedback_events").fetchone()[0] == 0


def test_mcp_search_rejects_extra_arguments(tmp_path):
    server = IntelliFileMcpServer(store=FeedbackStore(tmp_path / "prefs.db"))
    response = server.handle_request({
        "jsonrpc": "2.0", "id": 3, "method": "tools/call",
        "params": {"name": "search_index", "arguments": {
            "query": "fracture", "root": "/tmp", "include_sensitive": True,
        }},
    })
    assert response["result"]["isError"] is True
    assert server.store._conn.execute("SELECT COUNT(*) FROM feedback_events").fetchone()[0] == 0


def test_search_keeps_medical_files_blocked_when_local_medical_mode_is_enabled(tmp_path):
    from src.core import sensitive_barrier

    root = tmp_path / "approved-public-root"
    root.mkdir()
    report = root / "radiology-report.pdf"
    report.write_bytes(b"%PDF-1.4 synthetic fixture")
    index = tmp_path / "index"
    index.mkdir()
    _write_index(index, [str(report)], {str(report): "fracture synthetic report"})

    previous_mode = sensitive_barrier.medical_mode()
    try:
        sensitive_barrier.set_medical_mode("local")
        service = ReadOnlyIndexSearch(index_dir=index, roots=(root,))
        assert service.search("fracture")["results"] == []
    finally:
        sensitive_barrier.set_medical_mode(previous_mode)
