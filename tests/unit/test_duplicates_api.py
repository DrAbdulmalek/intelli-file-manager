"""اختبارات نقاط نهاية كشف التكرارات (الجزء 5.2) + detector نفسه

تغطي:
  - DuplicateDetector: تجميع التكرار التام (SHA-256) + suggested_keep + reclaimable
  - POST /api/duplicates/scan: التقرير والملخص + التحقق من عتبة التشابه
  - POST /api/duplicates/preview-deletion: ruleset مركّب → خطة dry_run
    (وسم الاحتفاظ + delete_flag فقط عند flag_redundant)
  - GET /api/duplicates/export-csv: BOM + رأس + صفوف keep/no + استبعاد غير المكرر
  - صندوق المسارات: رفض مجلد خارج النطاق
كل النقاط قراءة فقط — لا يلمس أي اختبار القرص إلا ملفات tmp_path.
"""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

pytest.importorskip("fastapi")

PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from fastapi.testclient import TestClient  # noqa: E402

from src.api import server  # noqa: E402
from src.core.duplicate_detector import DuplicateDetector  # noqa: E402
from src.core.file_inventory import FileInventory  # noqa: E402

# محتوى ثابت → SHA-256 متطابق دائمًا
DUP_BYTES = b"invoice-content-2026-" + b"A" * 512


@pytest.fixture
def api_client(monkeypatch, tmp_path):
    """عميل اختبار: صندوق مسارات = المجلد المؤقت، بلا مصادقة، بلا حواجز بيئية"""
    for var in ("INTELLIFILE_DRY_RUN", "IFM_DRY_RUN",
                "INTELLIFILE_PROTECTED_PATHS", "IFM_PROTECTED_PATHS"):
        monkeypatch.delenv(var, raising=False)
    monkeypatch.setenv("INTELLIFILE_ALLOWED_DIRS", str(tmp_path))
    monkeypatch.setattr(server, "_ALLOWED_DIRS", None)
    monkeypatch.setattr(server, "_API_KEY", "")
    return TestClient(server.create_app(), raise_server_exceptions=False)


def _make_dup_folder(tmp_path: Path) -> Path:
    """مجلد: 3 نسخ متطابقة تمامًا + ملف فريد (الممثل يُختار أبجديًا عند تعادل الحجم)"""
    folder = tmp_path / "pics"
    folder.mkdir(exist_ok=True)
    (folder / "copy_a.bin").write_bytes(DUP_BYTES)
    (folder / "copy_b.bin").write_bytes(DUP_BYTES)
    (folder / "copy_c.bin").write_bytes(DUP_BYTES)
    (folder / "unique.txt").write_text("ملف غير مكرر إطلاقًا", encoding="utf-8")
    return folder


def _scan(folder: Path) -> "object":
    records = list(FileInventory().scan(str(folder), recursive=True))
    return DuplicateDetector().detect(records)


# ─── 1) detector نفسه (أول تغطية له) ────────────────────────────────────────

class TestDuplicateDetector:
    def test_exact_grouping_and_reclaimable(self, tmp_path):
        folder = _make_dup_folder(tmp_path)
        report = _scan(folder)
        assert report.total_groups == 1          # مجموعة تام واحدة
        assert len(report.exact_groups) == 1
        group = report.exact_groups[0]
        assert len(group.files) == 3
        assert group.similarity == 1.0
        # reclaimable = مجموع المجموعة − أكبر ملف
        sizes = sorted(f.metadata.file_size for f in group.files)
        assert group.reclaimable_bytes == sum(sizes[:-1])
        assert report.total_reclaimable_bytes == group.reclaimable_bytes

    def test_suggested_keep_tie_breaks_alphabetical(self, tmp_path):
        folder = _make_dup_folder(tmp_path)
        report = _scan(folder)
        keep = report.exact_groups[0].suggested_keep
        assert keep is not None
        # محتوى متطابق = أحجام متساوية → max() بكسر التعادل أبجديًا يختار copy_c
        assert keep.metadata.file_name == "copy_c.bin"
        # الفريد لا يدخل أي مجموعة
        all_paths = [f.metadata.file_path
                     for g in report.exact_groups for f in g.files]
        assert all("unique" not in p for p in all_paths)

    def test_no_duplicates_yields_empty_report(self, tmp_path):
        folder = tmp_path / "clean"
        folder.mkdir()
        (folder / "only.txt").write_text("وحيد", encoding="utf-8")
        report = _scan(folder)
        assert report.total_groups == 0
        assert report.scanned_files == 1


# ─── 2) نقطة scan ───────────────────────────────────────────────────────────

class TestScanEndpoint:
    def test_scan_returns_summary_and_report(self, api_client, tmp_path):
        folder = _make_dup_folder(tmp_path)
        r = api_client.post("/api/duplicates/scan",
                            json={"folder_path": str(folder)})
        assert r.status_code == 200, r.text
        body = r.json()
        assert body["summary"]["total_groups"] == 1
        assert len(body["report"]["exact_groups"]) == 1
        group = body["report"]["exact_groups"][0]
        assert group["file_count"] == 3
        assert {f["file_name"] for f in group["files"]} == \
            {"copy_a.bin", "copy_b.bin", "copy_c.bin"}

    def test_threshold_out_of_range_rejected(self, api_client, tmp_path):
        r = api_client.post("/api/duplicates/scan", json={
            "folder_path": str(tmp_path), "similarity_threshold": 5.0})
        assert r.status_code == 422

    def test_sandbox_rejects_outside_folder(self, api_client, tmp_path):
        r = api_client.post("/api/duplicates/scan",
                            json={"folder_path": "/etc"})
        assert r.status_code == 403


# ─── 3) نقطة preview-deletion ───────────────────────────────────────────────

class TestPreviewDeletionEndpoint:
    def test_flag_redundant_plans_delete_for_redundant_only(
            self, api_client, tmp_path):
        folder = _make_dup_folder(tmp_path)
        r = api_client.post("/api/duplicates/preview-deletion", json={
            "folder_path": str(folder), "flag_redundant": True})
        assert r.status_code == 200, r.text
        body = r.json()
        types = [a["action"]["type"]
                 for a in body["plan"]["planned_actions"]]
        # الممثلان الزائدان (a وb) يحملان delete_flag — الممثل (c) يُوسم keep
        assert types.count("delete_flag") == 2
        keeper = next(a for a in body["plan"]["planned_actions"]
                      if a["file_name"] == "copy_c.bin")
        assert keeper["action"]["type"] == "tag"
        assert "duplicate:keep" in str(keeper["action"])
        # المجلد لم يُمَس — قراءة فقط
        assert (folder / "copy_a.bin").exists()

    def test_without_flag_no_delete_planned(self, api_client, tmp_path):
        folder = _make_dup_folder(tmp_path)
        r = api_client.post("/api/duplicates/preview-deletion", json={
            "folder_path": str(folder), "flag_redundant": False})
        assert r.status_code == 200, r.text
        types = [a["action"]["type"]
                 for a in r.json()["plan"]["planned_actions"]]
        assert "delete_flag" not in types
        assert types.count("tag") == 3  # keep + redundantان وسمان فقط


# ─── 4) نقطة export-csv ─────────────────────────────────────────────────────

class TestExportCsvEndpoint:
    def test_csv_structure_and_content(self, api_client, tmp_path):
        folder = _make_dup_folder(tmp_path)
        r = api_client.get("/api/duplicates/export-csv",
                           params={"folder_path": str(folder)})
        assert r.status_code == 200, r.text
        assert r.headers["content-type"].startswith("text/csv")
        assert "attachment" in r.headers.get("content-disposition", "")
        text = r.text
        assert text.startswith("\ufeff")          # BOM للعربية في Excel
        lines = text.lstrip("\ufeff").strip().split("\n")
        assert lines[0].startswith("group_type,group_index,signature")
        rows = lines[1:]
        assert len(rows) == 3                     # أعضاء المجموعة فقط
        keeps = [row.split(",")[4] for row in rows]
        assert keeps.count("yes") == 1            # الممثل واحد
        assert keeps.count("no") == 2
        assert "unique" not in text               # غير المكرر مستبعد

    def test_csv_query_validation(self, api_client, tmp_path):
        r = api_client.get("/api/duplicates/export-csv", params={
            "folder_path": str(tmp_path), "similarity_threshold": -1})
        assert r.status_code == 422
