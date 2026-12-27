# -*- coding: utf-8 -*-
"""اختبارات الهيكل الأولي للقراءة فقط لوضع أرشفة المصادر.

كل البيانات اصطناعية وتُولَّد في مجلدات مؤقتة (tmp_path) — لا بيانات
حقيقية ولا ملفات المالك إطلاقاً. الاختبارات تثبت:
  - صفر كتابة على مجلد المصدر (بصمات/أختام/قائمة مسارات قبل وبعد).
  - إعادة الإدخال idempotent (لا تضاعف السجلات).
  - التكرار التام عبر المصدرين مع المساحة القابلة للاسترداد.
  - الروابط الرمزية تُسجَّل ولا تُتبع ولا تدخل التكرار.
  - غير القابل للقراءة يُعلَّم ولا يُسقط بصمت.
  - حقوق المصدر الافتراضية unknown = منع الرفع.
"""
from __future__ import annotations

import hashlib
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from src.core import source_archive
from src.core.source_archive import (
    SourceArchiveError,
    build_report,
    find_exact_duplicates,
    ingest_source,
    load_all_records,
    load_source_records,
    write_report,
)

CONTENT_SHARED = "محتوى عربي مشترك بين مصدرين لتغطية المكرر التام\n" * 20
CONTENT_UNIQUE = "ملف فريد لا يوجد إلا في المصدر الأول\n"
EMPTY_SHA = hashlib.sha256(b"").hexdigest()


@pytest.fixture()
def two_sources(tmp_path: Path):
    """مصدران اصطناعيان: ملف مشترك (تكرار تام)، فريد، فارغ، بلا امتداد، عربي متداخل."""
    src1 = tmp_path / "CD-0001"
    (src1 / "مجلدات فرعية" / "صور").mkdir(parents=True)
    (src1 / "مجلدات فرعية" / "صور" / "الصورة المشتركة.txt").write_text(
        CONTENT_SHARED, encoding="utf-8")
    (src1 / "الفريد.txt").write_text(CONTENT_UNIQUE, encoding="utf-8")
    (src1 / "فارغ.txt").write_bytes(b"")
    (src1 / "بدون-امتداد").write_bytes(b"no extension here")

    src2 = tmp_path / "HDD-01"
    (src2 / "أرشيف قديم").mkdir(parents=True)
    (src2 / "أرشيف قديم" / "الصورة المشتركة - نسخة.txt").write_text(
        CONTENT_SHARED, encoding="utf-8")
    (src2 / "مستند.docx").write_bytes(b"PK fake docx bytes")
    return src1, src2


def _snapshot(source_dir: Path) -> dict:
    """بصمة كاملة لمجلد المصدر: كل مسار → (الحجم، mtime_ns، SHA-256)."""
    snap = {}
    for p in sorted(source_dir.rglob("*")):
        rel = p.relative_to(source_dir).as_posix()
        if p.is_symlink():
            snap[rel] = ("symlink", os.readlink(p))
        elif p.is_file():
            snap[rel] = (p.lstat().st_size, p.lstat().st_mtime_ns,
                         hashlib.sha256(p.read_bytes()).hexdigest())
        elif p.is_dir():
            snap[rel] = ("dir",)
    return snap


# ─── 1) الإدخال الأساسي ───────────────────────────────────────────────────

def test_ingest_counts_fields_and_rights(tmp_path, two_sources):
    src1, _ = two_sources
    ws = tmp_path / "workspace"
    rec = ingest_source(src1, ws)

    assert rec["id"] == "CD-0001"
    assert rec["rights"] == "unknown"          # الافتراضي: منع الرفع
    assert rec["status"] == "ingested"
    assert rec["hash_algorithm"] == "sha256"
    assert rec["original_path"] == str(src1.resolve())
    st = rec["stats"]
    assert st["files_total"] == 4              # المشترك + الفريد + الفارغ + بلا امتداد
    assert st["files_hashed"] == 4
    assert st["files_unreadable"] == 0
    assert st["empty_files"] == 1

    records = load_source_records(ws, "CD-0001")
    by_path = {r["original_path"]: r for r in records}
    assert len(records) == 4
    shared = by_path["مجلدات فرعية/صور/الصورة المشتركة.txt"]   # اسم عربي ومسار متداخل
    assert shared["source_id"] == "CD-0001"
    assert shared["sha256"] == hashlib.sha256(
        CONTENT_SHARED.encode("utf-8")).hexdigest()
    assert shared["category"] == "مستندات"
    assert by_path["فارغ.txt"]["sha256"] == EMPTY_SHA
    assert by_path["بدون-امتداد"]["category"] == "أخرى"
    # لا محتوى ملفات في السجلات — بصمات فقط
    assert "content" not in json.dumps(records, ensure_ascii=False)


# ─── 2) التكرار التام عبر المصادر ─────────────────────────────────────────

def test_cross_source_exact_duplicates(tmp_path, two_sources):
    src1, src2 = two_sources
    ws = tmp_path / "workspace"
    ingest_source(src1, ws)
    ingest_source(src2, ws, source_id="HDD-01")

    groups = find_exact_duplicates(ws)
    assert len(groups) == 1                    # الملف الفريد والمستند ليسا مكررين
    g = groups[0]
    assert g["sha256"] == hashlib.sha256(CONTENT_SHARED.encode("utf-8")).hexdigest()
    assert g["copy_count"] == 2
    origins = {c["source_id"] for c in g["copies"]}
    assert origins == {"CD-0001", "HDD-01"}    # النسختان عبر مصدرين مختلفين
    assert g["reclaimable_bytes"] == g["size_bytes"]   # نسخة زائدة واحدة


# ─── 3) إعادة الإدخال idempotent ──────────────────────────────────────────

def test_idempotent_reingest_no_record_duplication(tmp_path, two_sources):
    src1, _ = two_sources
    ws = tmp_path / "workspace"
    ingest_source(src1, ws)
    # إدخال مصدر ثانٍ ثم إعادة إدخال الأول مرتين
    src2 = tmp_path / "HDD-01"
    (src2 / "d.txt").write_text("different\n", encoding="utf-8")
    ingest_source(src2, ws)
    before = load_all_records(ws)
    first_run = sorted((r["source_id"], r["original_path"], r["sha256"], r["size_bytes"])
                       for r in before)

    ingest_source(src1, ws)                    # إعادة تشغيل على المصدر نفسه
    ingest_source(src1, ws, source_id="CD-0001")

    after = load_all_records(ws)
    second_run = sorted((r["source_id"], r["original_path"], r["sha256"], r["size_bytes"])
                        for r in after)
    assert first_run == second_run             # لا تضاعف ولا تغيّر
    assert sum(1 for r in after if r["source_id"] == "CD-0001") == 4
    assert len(find_exact_duplicates(ws)) == 1


# ─── 4) صفر كتابة على مجلد المصدر ─────────────────────────────────────────

def test_zero_writes_to_source(tmp_path, two_sources):
    src1, src2 = two_sources
    ws = tmp_path / "workspace"
    before = _snapshot(src1)

    ingest_source(src1, ws)
    ingest_source(src2, ws)
    write_report(ws)                           # التقرير كله داخل workspace

    after = _snapshot(src1)
    assert before == after                     # نفس المسارات والأحجام والأختام والبصمات
    # ولا ملف جديد داخل المصدر (لا source.json ولا سجلات داخلية)
    assert not (src1 / "source.json").exists()
    assert not any(p.name in {"source.json", "records.jsonl"} for p in src1.rglob("*"))


# ─── 5) الروابط الرمزية: تسجيل دون تتبع ───────────────────────────────────

def test_symlink_recorded_not_followed(tmp_path):
    src = tmp_path / "USB-03"
    src.mkdir()
    (src / "داخل.txt").write_text("داخل المصدر\n", encoding="utf-8")
    outside = tmp_path / "خارج-المصدر.txt"
    outside.write_text("محتوى خارجي يجب ألا يُجرد عبر الرابط\n", encoding="utf-8")
    os.symlink(outside, src / "رابط-خارجي.txt")
    os.symlink(tmp_path, src / "رابط-مجلد")

    ws = tmp_path / "workspace"
    ingest_source(src, ws)
    records = {r["original_path"]: r for r in load_source_records(ws, "USB-03")}

    link = records["رابط-خارجي.txt"]
    assert link["status"] == "ok" or link["kind"] == "symlink_file"
    assert link["kind"] == "symlink_file"
    assert link["sha256"] is None              # لا بصمة لمحتوى الهدف
    assert link["symlink_target"] == str(outside)
    assert records["رابط-مجلد"]["kind"] == "symlink_dir"
    # محتوى الهدف الخارجي لم يدخل الجرد ولا مجموعات التكرار
    assert len(records) == 3
    assert find_exact_duplicates(ws) == []
    # والملف الأصلي داخل المصدر جُرد كملف منتظم
    assert records["داخل.txt"]["sha256"] == hashlib.sha256("داخل المصدر\n".encode("utf-8")).hexdigest()


# ─── 6) غير القابل للقراءة: علامة لا إسقاط ────────────────────────────────

def test_unreadable_flagged_not_dropped(tmp_path, monkeypatch):
    src = tmp_path / "CD-0002"
    src.mkdir()
    locked = src / "مقفل.txt"
    locked.write_text("لا يمكن قراءتي\n", encoding="utf-8")
    readable = src / "مفتوح.txt"
    readable.write_text("قابل للقراءة\n", encoding="utf-8")
    ws = tmp_path / "workspace"

    if hasattr(os, "geteuid") and os.geteuid() == 0:
        # الجذر يقرأ ما شاء: نحاكي رفض القراءة عند تجزئة هذا الملف تحديداً
        real = source_archive.compute_sha256

        def fake_sha256(file_path, *a, **kw):
            if Path(file_path).name == "مقفل.txt":
                raise PermissionError(13, "Permission denied (محاكاة)")
            return real(file_path, *a, **kw)

        monkeypatch.setattr(source_archive, "compute_sha256", fake_sha256)
    else:
        locked.chmod(0o000)
    try:
        ingest_source(src, ws)
    finally:
        if not (hasattr(os, "geteuid") and os.geteuid() == 0):
            locked.chmod(0o600)

    records = {r["original_path"]: r for r in load_source_records(ws, "CD-0002")}
    assert records["مقفل.txt"]["status"] == "unreadable"
    assert records["مقفل.txt"]["sha256"] is None
    assert records["مقفل.txt"]["error"]        # السبب مسجّل
    assert records["مقفل.txt"]["size_bytes"] > 0
    assert records["مفتوح.txt"]["status"] == "ok"
    # الملف المعلَّم يظهر في التقرير ولا يدخل مجموعات التكرار
    report = build_report(ws)
    assert report["totals"]["files_unreadable"] == 1


# ─── 7) فصل المصدر عن مجلد العمل ──────────────────────────────────────────

def test_workspace_inside_source_rejected(tmp_path):
    src = tmp_path / "CD-0003"
    src.mkdir()
    (src / "a.txt").write_text("x\n", encoding="utf-8")
    with pytest.raises(SourceArchiveError):
        ingest_source(src, src / "index")      # workspace داخل المصدر
    with pytest.raises(SourceArchiveError):
        ingest_source(src, src)                # نفس المجلد
    with pytest.raises(SourceArchiveError):
        ingest_source(src, tmp_path)           # المصدر داخل workspace


# ─── 8) التقرير JSON + Markdown ───────────────────────────────────────────

def test_report_json_and_md(tmp_path, two_sources):
    src1, src2 = two_sources
    ws = tmp_path / "workspace"
    ingest_source(src1, ws)
    ingest_source(src2, ws)
    json_path, md_path = write_report(ws)

    data = json.loads(json_path.read_text(encoding="utf-8"))
    assert data["rights_default"] == "unknown"
    assert data["totals"]["sources"] == 2
    assert data["totals"]["duplicate_groups"] == 1
    assert data["totals"]["reclaimable_bytes"] > 0

    md = md_path.read_text(encoding="utf-8")
    assert "قراءة فقط" in md
    assert "CD-0001" in md and "HDD-01" in md
    assert "القرار للمالك" in md               # لا قرارات آلية
    # إعادة توليد التقرير لا تضاعف شيئاً (idempotent)
    write_report(ws)
    assert json.loads(json_path.read_text(encoding="utf-8"))["totals"] == data["totals"]


# ─── 9) واجهة AgentCLI ────────────────────────────────────────────────────

def test_agent_cli_ingest_and_report(tmp_path, two_sources):
    from src.core.agent_cli import AgentCLI

    src1, src2 = two_sources
    ws = tmp_path / "workspace"
    cli = AgentCLI()

    r1 = cli.execute_command("source-archive", [
        "ingest", "--source", str(src1), "--source", str(src2),
        "--id", "CD-0001", "--id", "HDD-01", "--workspace", str(ws)])
    assert r1["success"] is True
    assert r1["sources"] == ["CD-0001", "HDD-01"]

    r2 = cli.execute_command("source-archive", ["report", "--workspace", str(ws)])
    assert r2["success"] is True
    assert r2["totals"]["duplicate_groups"] == 1
    assert Path(r2["report_json"]).is_file() and Path(r2["report_md"]).is_file()

    r3 = cli.execute_command("source-archive", [])
    assert r3["success"] is False              # stage مجهول

    r4 = cli.execute_command("source-archive",
                             ["sort", "--workspace", str(ws)])
    assert r4["success"] is True               # خطة فرز داخل workspace فقط
    assert Path(r4["plan_file"]).is_file()

    r5 = cli.execute_command("source-archive",
                             ["export", "--workspace", str(ws)])
    assert r5["success"] is True               # حزم داخل workspace فقط
    assert r5["summary"]["exported_files"] == 0   # unknown = منع التصدير
    assert Path(r5["report_md"]).is_file()


# ─── 10) e2e عبر نقطة الدخول main.py ─────────────────────────────────────

def test_main_entrypoint_e2e(tmp_path, two_sources):
    src1, _ = two_sources
    ws = tmp_path / "workspace"
    code = (
        "import sys; sys.path.insert(0, {root!r});"
        "sys.argv = ['intellifile', 'source-archive', 'ingest',"
        " '--source', {src!r}, '--workspace', {ws!r}];"
        "from src.main import main; main()"
    ).format(root=str(Path(__file__).resolve().parents[2]), src=str(src1), ws=str(ws))
    proc = subprocess.run([sys.executable, "-c", code], capture_output=True,
                          text=True, timeout=120, cwd=str(Path(__file__).resolve().parents[2]))
    assert proc.returncode == 0, proc.stderr[-800:]
    assert load_source_records(ws, "CD-0001")
    assert (ws / "sources" / "CD-0001" / "source.json").is_file()


# ─── 11) مرحلة sort: خطة فرز داخل workspace فقط ─────────────────────────

def _ingest_both(tmp_path, two_sources):
    src1, src2 = two_sources
    ws = tmp_path / "workspace"
    ingest_source(src1, ws, source_id="CD-0001")
    ingest_source(src2, ws, source_id="HDD-01")
    return src1, src2, ws


def test_sort_plan_destinations_and_rights_gate(tmp_path, two_sources):
    from src.core.source_archive import sort_workspace

    _, _, ws = _ingest_both(tmp_path, two_sources)
    summary = sort_workspace(ws)
    plan = [json.loads(line) for line in
            Path(summary["plan_file"]).read_text(encoding="utf-8").splitlines()
            if line.strip()]
    assert summary["records"] == len(plan) == 6
    # الحقوق unknown في المصدرين: لا سجل يسمح تصديره مهما كان تصنيفه
    assert summary["export_allowed_records"] == 0
    assert summary["export_blocked_records"] == 6
    assert all(e["export_allowed"] is False for e in plan)
    # نسخة المكرر الثانية مراجعة، والمرجعية فرز اعتيادي
    dups = [e for e in plan if e["review_reason"] == "duplicate_review"]
    assert len(dups) == 1
    assert dups[0]["duplicate_of"]["source_id"] == "CD-0001"
    sorted_entries = [e for e in plan
                      if str(e["destination"]).startswith("sorted/")]
    assert sorted_entries
    assert all(e["proposed_path"].startswith("sorted/") for e in sorted_entries)
    # الخطة نص فقط: لا مجلد sorted فعلي ولا نسخ داخل workspace
    assert not (ws / "sorted").exists()


def test_sort_zero_writes_to_source_and_idempotent(tmp_path, two_sources):
    from src.core.source_archive import sort_workspace

    src1, src2, ws = _ingest_both(tmp_path, two_sources)
    before1, before2 = _snapshot(src1), _snapshot(src2)
    first = sort_workspace(ws)
    plan_first = Path(first["plan_file"]).read_text(encoding="utf-8")
    second = sort_workspace(ws)
    plan_second = Path(second["plan_file"]).read_text(encoding="utf-8")
    assert _snapshot(src1) == before1 and _snapshot(src2) == before2
    assert plan_first == plan_second            # idempotent حرفياً
    assert first["destinations"] == second["destinations"]


def test_sort_pii_suspect_filename_goes_to_review(tmp_path):
    from src.core.source_archive import sort_workspace

    src = tmp_path / "CD-0002"
    src.mkdir()
    (src / "contact owner@example.com.txt").write_text("x", encoding="utf-8")
    (src / "عادي.txt").write_text("y", encoding="utf-8")
    ws = tmp_path / "workspace"
    ingest_source(src, ws, source_id="CD-0002")
    summary = sort_workspace(ws)
    plan = [json.loads(line) for line in
            Path(summary["plan_file"]).read_text(encoding="utf-8").splitlines()
            if line.strip()]
    pii = [e for e in plan if e["review_reason"] == "pii_suspect"]
    assert len(pii) == 1 and pii[0]["pii_counts"]
    assert summary["review_reasons"].get("pii_suspect") == 1


def test_sort_without_ingest_rejected(tmp_path):
    from src.core.source_archive import sort_workspace

    with pytest.raises(SourceArchiveError):
        sort_workspace(tmp_path / "empty-workspace")


# ─── 12) مرحلة export: حزم داخل workspace فقط ببوابتي الحقوق وPII ────────

def _approve_rights(ws, source_id, rights="own_work"):
    path = ws / "sources" / source_id / "source.json"
    data = json.loads(path.read_text(encoding="utf-8"))
    data["rights"] = rights
    path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")


def test_export_rights_gate_unknown_exports_nothing(tmp_path, two_sources):
    from src.core.source_archive import export_workspace, sort_workspace

    _, _, ws = _ingest_both(tmp_path, two_sources)
    sort_workspace(ws)
    summary = export_workspace(ws)
    # الحقوق unknown في المصدرين: صفر تصدير وكل الاستبعاد موثق بالسبب
    assert summary["exported_files"] == 0
    assert summary["packages"] == []
    assert summary["excluded_files"] == summary["plan_records"] == 6
    assert summary["exclusion_reasons"] == {"rights_not_approved:unknown": 6}
    assert (ws / "reports" / "export-report.md").is_file()


def test_export_approved_source_package_and_exclusions(tmp_path, two_sources):
    from src.core.source_archive import export_workspace, sort_workspace

    src1, src2, ws = _ingest_both(tmp_path, two_sources)
    _approve_rights(ws, "CD-0001")          # مصدر واحد معتمد فقط
    sort_workspace(ws)
    before1, before2 = _snapshot(src1), _snapshot(src2)
    summary = export_workspace(ws)
    assert _snapshot(src1) == before1 and _snapshot(src2) == before2
    # ملفات CD-0001 الأربعة مؤهلة (المرجعية للمكرر منها)، وHDD-01 محظور
    assert summary["exported_files"] == 4
    assert [p["source_id"] for p in summary["packages"]] == ["CD-0001"]
    assert summary["exclusion_reasons"] == {"rights_not_approved:unknown": 2}
    pkg = ws / "exports" / "CD-0001"
    assert (pkg / "metadata.json").is_file()
    assert (pkg / "DATASET_CARD.md").is_file()
    assert (pkg / "SHA256SUMS").is_file()
    meta = json.loads((pkg / "metadata.json").read_text(encoding="utf-8"))
    assert meta["rights"] == "own_work" and meta["files_count"] == 4
    for f in meta["files"]:
        copied = ws / "exports" / f["export_path"]
        assert hashlib.sha256(copied.read_bytes()).hexdigest() == f["sha256"]
    # لا نسخة من المصدر غير المعتمد داخل exports
    assert not (ws / "exports" / "HDD-01").exists()


def test_export_excludes_pii_and_duplicate_review(tmp_path):
    from src.core.source_archive import export_workspace, sort_workspace

    src = tmp_path / "CD-0003"
    src.mkdir()
    (src / "نظيف.txt").write_text("محتوى نظيف", encoding="utf-8")
    (src / "نسخة.txt").write_text("محتوى نظيف", encoding="utf-8")
    (src / "contact owner@example.com.txt").write_text("x", encoding="utf-8")
    ws = tmp_path / "workspace"
    ingest_source(src, ws, source_id="CD-0003")
    _approve_rights(ws, "CD-0003", rights="public_domain")
    sort_workspace(ws)
    summary = export_workspace(ws)
    # المرجعية وحدها تُصدَّر؛ المكرر وPII مستبعدان موثقين
    assert summary["exported_files"] == 1
    assert summary["exclusion_reasons"].get("review:duplicate_review") == 1
    assert summary["exclusion_reasons"].get("review:pii_suspect") == 1
    exported_names = [json.loads(line)["original_path"] for line in
                      Path(summary["manifest_file"]).read_text(
                          encoding="utf-8").splitlines() if line.strip()]
    assert exported_names == ["نسخة.txt"] or exported_names == ["نظيف.txt"]


def test_export_idempotent_and_rights_revocation(tmp_path, two_sources):
    from src.core.source_archive import export_workspace, sort_workspace

    _, _, ws = _ingest_both(tmp_path, two_sources)
    _approve_rights(ws, "CD-0001")
    sort_workspace(ws)
    first = export_workspace(ws)
    manifest_first = Path(first["manifest_file"]).read_text(encoding="utf-8")
    second = export_workspace(ws)
    manifest_second = Path(second["manifest_file"]).read_text(encoding="utf-8")
    assert manifest_first == manifest_second
    assert first["exported_files"] == second["exported_files"] == 4
    # سحب اعتماد الحقوق بعد sort يوقف التصدير ويزيل الحزمة المدارة
    _approve_rights(ws, "CD-0001", rights="unknown")
    third = export_workspace(ws)
    assert third["exported_files"] == 0
    assert third["removed_stale_managed_files"] == 4
    assert not list((ws / "exports" / "CD-0001" / "files").rglob("*.txt"))


def test_export_before_sort_rejected(tmp_path, two_sources):
    from src.core.source_archive import export_workspace

    _, _, ws = _ingest_both(tmp_path, two_sources)
    with pytest.raises(SourceArchiveError):
        export_workspace(ws)


def test_reingest_preserves_owner_fields(tmp_path):
    """إعادة ingest لا تمسح حقوق المالك وعنوانه وملاحظاته وتاريخ التفريغ."""
    import json as _json

    from src.core.source_archive import ingest_source

    src = tmp_path / "CD-0009"
    src.mkdir()
    (src / "كتاب.txt").write_text("محتوى", encoding="utf-8")
    ws = tmp_path / "ws"
    ingest_source(src, ws, source_id="CD-0009")
    meta_path = ws / "sources" / "CD-0009" / "source.json"
    meta = _json.loads(meta_path.read_text(encoding="utf-8"))
    meta.update({"rights": "own_work", "title": "أقراص الوالد",
                 "notes": "ملاحظة مالك", "dumped_at": "2026-12-28"})
    meta_path.write_text(_json.dumps(meta, ensure_ascii=False), encoding="utf-8")
    again = ingest_source(src, ws, source_id="CD-0009")
    assert again["rights"] == "own_work"
    assert again["title"] == "أقراص الوالد"
    assert again["notes"] == "ملاحظة مالك"
    assert again["dumped_at"] == "2026-12-28"
