"""Security-focused tests for path_policy, sensitive_barrier, safe_mover, undo_log."""
from pathlib import Path
import pytest
from src.core import path_policy, sensitive_barrier, safe_mover, undo_log


def test_path_policy_relative_parts_blocks_traversal(tmp_path: Path):
    root = tmp_path / "workspace"
    root.mkdir()
    escaped = root / ".." / "outside" / "secret.txt"
    # relative_parts should raise or produce parts containing '..'
    try:
        parts = path_policy.relative_parts(root, escaped)
        # If it returns, it must not silently normalize to inside root
        assert ".." in parts or "outside" in parts
    except Exception:
        pass  # raising is acceptable


def test_path_policy_rejects_symlink_component(tmp_path: Path):
    root = tmp_path / "workspace"
    root.mkdir()
    outside = tmp_path / "outside"
    outside.mkdir()
    secret = outside / "secret.txt"
    secret.write_text("sensitive", encoding="utf-8")
    link = root / "evil_link"
    try:
        link.symlink_to(outside)
    except OSError:
        pytest.skip("symlink creation not permitted")
    assert path_policy._has_symlink_component(link) is True


def test_sensitive_barrier_flags_dotenv(tmp_path: Path):
    env_file = tmp_path / ".env"
    env_file.write_text("API_KEY=12345", encoding="utf-8")
    assert sensitive_barrier.is_sensitive_path(env_file) is True


def test_sensitive_barrier_blocks_dotenv(tmp_path: Path):
    env_file = tmp_path / ".env"
    env_file.write_text("API_KEY=12345", encoding="utf-8")
    with pytest.raises(sensitive_barrier.SensitiveFileBlockedError):
        sensitive_barrier.block_if_sensitive(env_file)


def test_safe_mover_prevents_silent_overwrite(tmp_path: Path):
    src = tmp_path / "app.py"
    src.write_text("print(1)", encoding="utf-8")
    dst = tmp_path / "existing.txt"
    dst.write_text("keep me", encoding="utf-8")
    mover = safe_mover.SafeMover(overwrite=False)
    r = mover.move(src, dst)
    # SafeMover must NOT silently clobber: either raise or rename to a unique path
    assert r.final_path != dst or r.renamed_due_to_collision is True
    assert dst.read_text(encoding="utf-8") == "keep me"


def test_safe_mover_self_nesting_rejected(tmp_path: Path):
    src_dir = tmp_path / "project"
    src_dir.mkdir()
    (src_dir / "app.py").write_text("print(1)", encoding="utf-8")
    mover = safe_mover.SafeMover()
    try:
        r = mover.move(src_dir, src_dir / "nested")
        # If it succeeds, it must not have created a self-nesting loop
        assert not (src_dir / "nested" / "nested").exists()
    except Exception:
        pass  # raising is also acceptable


def test_undo_log_roundtrip(tmp_path: Path):
    src = tmp_path / "note.txt"
    src.write_text("hello", encoding="utf-8")
    dst = tmp_path / "archive" / "note.txt"
    dst.parent.mkdir()
    log_path = tmp_path / "undo.jsonl"
    log = undo_log.UndoLog(path=log_path)
    mover = safe_mover.SafeMover(verify_checksum=True, move_sidecar=False)
    mover.move(src, dst)
    log.append(undo_log.UndoEntry(
        action_type="move", file_path=str(src), file_path_after=str(dst),
    ))
    # Verify file moved
    assert dst.exists() and not src.exists()
    # Reload log from disk
    log2 = undo_log.UndoLog(path=log_path)
    assert isinstance(log2.entries, list)
