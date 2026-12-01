"""اختبارات الجرد القابل للاستئناف (InventorySession) — offline بالكامل.

تغطي الأنماط المنقولة من خط كتب gdrive: الدفتر والاستئناف، بصمة التغيّر،
الميزانية الزمنية، تقليم الأسراب، الترتيب الحتمي، إحصاء الفروع، والحفظ
التدريجي الذي ينجو من انقطاع قاسٍ.
"""
import json

import pytest

from src.core.inventory_session import (
    DEFAULT_SKIP_DIRS,
    InventorySession,
    natural_key,
)


def _mk_tree(base):
    """شجرة اختبار: فرعان + ملف جذري + أسراب ضجيج"""
    (base / "Python").mkdir(parents=True)
    (base / "Java").mkdir()
    (base / "venv").mkdir()           # سرب ضجيج
    (base / "node_modules").mkdir()   # سرب ضجيج
    (base / ".hidden").mkdir()        # مخفي
    for i, name in [(1, "intro.pdf"), (2, "file9.pdf"), (10, "file10.pdf")]:
        (base / "Python" / name).write_bytes(b"P" * (100 + i))
    (base / "Java" / "core.pdf").write_bytes(b"J" * 50)
    (base / "root.pdf").write_bytes(b"R" * 30)
    (base / "venv" / "junk.pdf").write_bytes(b"V" * 10)
    (base / "node_modules" / "junk2.pdf").write_bytes(b"N" * 10)
    (base / ".hidden" / "secret.pdf").write_bytes(b"H" * 10)


@pytest.mark.unit
def test_full_scan_records_exactly_once(tmp_path):
    root, state = tmp_path / "lib", tmp_path / "state.json"
    _mk_tree(root)
    sess = InventorySession(str(root), str(state))
    summary = sess.run()
    assert summary.processed == 5          # Python×3 + Java×1 + root.pdf
    assert summary.skipped_done == 0
    overall = sess.overall()
    assert overall["done_files"] == 5
    assert state.exists()
    data = json.loads(state.read_text(encoding="utf-8"))
    assert data["schema_version"] == 1 and data["done"]["root.pdf"]["size"] == 30
    # إعادة الجولة: كل شيء مُنجز — صفر معالجة وصفر تكرار
    again = sess.run()
    assert again.processed == 0 and again.skipped_done == 5


@pytest.mark.unit
def test_resume_after_partial_run(tmp_path):
    """نمط الجولات: حد ملفات → خروج → جلسة جديدة → استئناف حتى الاكتمال"""
    root, state = tmp_path / "lib", tmp_path / "state.json"
    _mk_tree(root)
    s1 = InventorySession(str(root), str(state))
    s1.run(max_files=2)
    s2 = InventorySession(str(root), str(state))   # جلسة جديدة تقرأ الدفتر
    final = s2.run()
    assert final.processed == 3
    assert s2.overall()["done_files"] == 5


@pytest.mark.unit
def test_changed_file_is_reprocessed(tmp_path):
    root, state = tmp_path / "lib", tmp_path / "state.json"
    _mk_tree(root)
    sess = InventorySession(str(root), str(state))
    sess.run()
    # تغيير ملف (حجم مختلف) → بصمة جديدة → إعادة معالجة وتحديث الإجمالي
    (root / "Java" / "core.pdf").write_bytes(b"J" * 500)
    summary = sess.run()
    assert summary.processed == 1 and summary.skipped_done == 4
    assert sess._state["done"]["Java/core.pdf"]["size"] == 500
    assert sess.overall()["total_size_bytes"] == 30 + 500 + 101 + 102 + 110


@pytest.mark.unit
def test_budget_stops_cleanly_and_flushes(tmp_path):
    root, state = tmp_path / "lib", tmp_path / "state.json"
    _mk_tree(root)
    sess = InventorySession(str(root), str(state), flush_every=1)
    summary = sess.run(budget_seconds=1e-6, max_files=1)
    assert summary.processed == 1
    assert state.exists()               # الحالة دُفّقت رغم التوقف المبكر
    sess.run()                          # الاستئناف يكمل الباقي
    assert sess.overall()["done_files"] == 5


@pytest.mark.unit
def test_junk_pruned_and_hash_optional(tmp_path):
    root, state = tmp_path / "lib", tmp_path / "state.json"
    _mk_tree(root)
    sess = InventorySession(str(root), str(state), hash_files=True)
    sess.run()
    done = sess._state["done"]
    assert not any(rel.startswith(("venv/", "node_modules/", ".hidden/")) for rel in done)
    assert all("sha256" in rec for rec in done.values())
    assert done["root.pdf"]["sha256"] != done["Java/core.pdf"]["sha256"]


@pytest.mark.unit
def test_deterministic_natural_order(tmp_path):
    root, s1p, s2p = tmp_path / "lib", tmp_path / "a.json", tmp_path / "b.json"
    _mk_tree(root)
    order1 = [str(p.relative_to(root)) for p in
              InventorySession(str(root), str(s1p))._iter_candidates()]
    order2 = [str(p.relative_to(root)) for p in
              InventorySession(str(root), str(s2p))._iter_candidates()]
    assert order1 == order2
    # الترتيب الطبيعي: file10 بعد file9 عددياً لا لفظياً
    assert natural_key("Python/file9.pdf") < natural_key("Python/file10.pdf")
    assert order1.index("Python/file9.pdf") < order1.index("Python/file10.pdf")


@pytest.mark.unit
def test_branch_stats_and_ext_histogram(tmp_path):
    root, state = tmp_path / "lib", tmp_path / "state.json"
    _mk_tree(root)
    sess = InventorySession(str(root), str(state))
    sess.run()
    bs = sess.branch_stats()
    assert bs["Python"] == {"files": 3, "bytes": 101 + 102 + 110}
    assert bs["Java"] == {"files": 1, "bytes": 50}
    assert bs["root.pdf"] == {"files": 1, "bytes": 30}   # ملف جذري = فرع باسمه
    assert ("pdf", 5) in sess.ext_histogram()


@pytest.mark.unit
def test_reset_clears_ledger(tmp_path):
    root, state = tmp_path / "lib", tmp_path / "state.json"
    _mk_tree(root)
    sess = InventorySession(str(root), str(state))
    sess.run()
    sess.reset()
    assert sess.pending_estimate() == 5
    assert json.loads(state.read_text(encoding="utf-8"))["done"] == {}


@pytest.mark.unit
def test_corrupt_state_starts_fresh(tmp_path):
    root, state = tmp_path / "lib", tmp_path / "state.json"
    _mk_tree(root)
    state.write_text("{not valid json", encoding="utf-8")
    sess = InventorySession(str(root), str(state))
    assert sess.pending_estimate() == 5   # بدأ من جديد بدل الانهيار


@pytest.mark.unit
def test_skip_dirs_default_parity():
    """اتساق الاستثناءات الافتراضية مع FileInventory (الجرد = الفهرسة)"""
    assert DEFAULT_SKIP_DIRS is not None
    assert {"__pycache__", "node_modules", ".git", ".venv", "venv"} <= set(DEFAULT_SKIP_DIRS)
