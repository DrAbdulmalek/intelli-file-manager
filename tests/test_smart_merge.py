"""Unit tests for SmartMerge — docker-free, tmp_path based.

يغطي:
  - dry-run لا يحرك أي ملف (no-op) مع إنتاج تقرير.
  - الملف الفريد يُنقل محافظًا على المسار النسبي.
  - التكرار (نفس SHA-256) يذهب إلى _Merge_Duplicates ولا يُحذف.
  - التعارض (نفس الاسم+الحجم، محتوى مختلف) يُبقي النسختين بلاحقة _sorted2.
"""
from __future__ import annotations

from pathlib import Path

import pytest

from src.core.smart_merge import SmartMerge, MergeOptions


def _make_tree(root: Path) -> None:
    """يبني sorted/ و sorted2/ بمخطط بسيط."""
    (root / "sorted").mkdir()
    (root / "sorted2" / "dictionaries").mkdir(parents=True)
    # فريد
    (root / "sorted2" / "dictionaries" / "unique.txt").write_text("unique", encoding="utf-8")
    # تكرار تام: نفس المحتوى في sorted و sorted2
    (root / "sorted" / "dictionaries").mkdir()
    (root / "sorted" / "dictionaries" / "dup.txt").write_text("same", encoding="utf-8")
    (root / "sorted2" / "dictionaries" / "dup.txt").write_text("same", encoding="utf-8")
    # تعارض: نفس الاسم والحجم، محتوى مختلف
    (root / "sorted" / "dictionaries" / "conflict.txt").write_text("AAAA", encoding="utf-8")
    (root / "sorted2" / "dictionaries" / "conflict.txt").write_text("BBBB", encoding="utf-8")


def _opts(root: Path) -> MergeOptions:
    return MergeOptions(root=str(root), folder="dictionaries")


def test_dry_run_moves_nothing(tmp_path: Path) -> None:
    _make_tree(tmp_path)
    before = sorted(p.name for p in (tmp_path / "sorted2" / "dictionaries").iterdir())
    report = SmartMerge(_opts(tmp_path)).run(execute=False)

    assert report.dry_run is True
    # لم يتحرك شيء
    after = sorted(p.name for p in (tmp_path / "sorted2" / "dictionaries").iterdir())
    assert before == after
    s = report.summary()
    assert s["unique"] == 1
    assert s["duplicates"] == 1
    assert s["conflicts"] == 1
    # أنتج المخرجات
    assert Path(report.log_path).exists()
    assert Path(report.json_path).exists()
    assert Path(report.html_path).exists()


def test_execute_unique_moved(tmp_path: Path) -> None:
    _make_tree(tmp_path)
    SmartMerge(_opts(tmp_path)).run(execute=True)
    assert (tmp_path / "sorted" / "dictionaries" / "unique.txt").exists()
    assert not (tmp_path / "sorted2" / "dictionaries" / "unique.txt").exists()


def test_execute_duplicate_to_dup_dir(tmp_path: Path) -> None:
    _make_tree(tmp_path)
    SmartMerge(_opts(tmp_path)).run(execute=True)
    # نسخة المصدر تذهب إلى _Merge_Duplicates، لا تُحذف
    dup = tmp_path / "_Merge_Duplicates" / "dictionaries" / "dup.txt"
    assert dup.exists()
    assert dup.read_text(encoding="utf-8") == "same"
    # الأصلي في sorted ما زال موجودًا
    assert (tmp_path / "sorted" / "dictionaries" / "dup.txt").exists()


def test_execute_conflict_keeps_both(tmp_path: Path) -> None:
    _make_tree(tmp_path)
    SmartMerge(_opts(tmp_path)).run(execute=True)
    # original sorted
    assert (tmp_path / "sorted" / "dictionaries" / "conflict.txt").read_text(encoding="utf-8") == "AAAA"
    # نسخة المصدر بلاحقة _sorted2
    s2 = tmp_path / "sorted" / "dictionaries" / "conflict_sorted2.txt"
    assert s2.exists()
    assert s2.read_text(encoding="utf-8") == "BBBB"


def test_missing_folder_raises(tmp_path: Path) -> None:
    (tmp_path / "sorted").mkdir()
    (tmp_path / "sorted2").mkdir()
    with pytest.raises(FileNotFoundError):
        SmartMerge(MergeOptions(root=str(tmp_path), folder="nope")).run(execute=False)
