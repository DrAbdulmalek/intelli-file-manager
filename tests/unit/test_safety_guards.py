"""اختبارات حواجز الأمان وعقد الخطأ الموحد (الجزءان 7.2 و7.3)

تغطي:
  - تسلسل IFMException: code + message_ar + status_code
  - is_protected: أشجار النظام + الجذور الذاتية + env إضافي + fail-safe
  - load_safety_settings: INTELLIFILE_ أساسًا وIFM_ بديلاً + قيم تالفة
  - الحواجز عبر API: DRY_RUN يمنع التنفيذ، batch_too_large، protected_path،
    والمعالج العام يحوّل الانهيار إلى 500 JSON عربي
"""

from __future__ import annotations

import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

pytest.importorskip("fastapi")

PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from fastapi.testclient import TestClient  # noqa: E402

from src.api import server  # noqa: E402
from src.core import safety_guards  # noqa: E402
from src.core.exceptions import (  # noqa: E402
    BatchTooLargeError,
    FileNotFoundErrorIFM,
    IFMException,
    OllamaUnavailable,
    PermissionDeniedIFM,
    ProtectedPathError,
)
from src.core.safety_guards import (  # noqa: E402
    guard_batch_size,
    guard_protected_planned,
    is_protected,
    load_safety_settings,
    protected_hits,
)


RULES_PAYLOAD_BASE = {
    "ruleset_name": "safety-test",
    "rules": [{
        "name": "move-invoice-txt",
        "conditions": [
            {"field": "extension", "op": "in", "value": ["txt"]},
            {"field": "file_name", "op": "contains", "value": "invoice"},
        ],
        "actions": [{"type": "move", "target": "Invoices"}],
    }],
}


# ─── 1) عقد الاستثناءات ─────────────────────────────────────────────────────

class TestExceptionsContract:
    def test_every_exception_has_full_contract(self):
        """كل استثناء يحمل code + message_ar عربية + status_code صحيح"""
        for exc_cls in (FileNotFoundErrorIFM, PermissionDeniedIFM,
                        ProtectedPathError, BatchTooLargeError,
                        OllamaUnavailable):
            assert exc_cls.code and isinstance(exc_cls.code, str)
            assert exc_cls.message_ar
            assert "\u0600" <= exc_cls.message_ar[0] <= "\u06FF"  # عربي
            assert 400 <= exc_cls.status_code < 600

    def test_custom_message_and_code_override(self):
        exc = ProtectedPathError("رسالة مخصصة", detail="/etc/x", code="custom")
        assert exc.message_ar == "رسالة مخصصة"
        assert exc.code == "custom"
        assert exc.detail == "/etc/x"
        assert exc.status_code == 403


# ─── 2) is_protected ────────────────────────────────────────────────────────

class TestIsProtected:
    def test_system_trees_protected(self):
        assert is_protected("/etc/passwd") is True
        assert is_protected("/usr/bin/python3") is True
        assert is_protected("/var/log/syslog") is True
        assert is_protected("C:\\Windows\\System32\\cmd.exe") is True
        assert is_protected("C:\\Program Files\\SomeApp\\app.exe") is True

    def test_self_roots_protected_but_children_free(self):
        assert is_protected("/") is True
        assert is_protected("/home") is True
        assert is_protected("/home") is True
        # ما تحت /home عادي — هذا هو الفرق الجوهري عن حماية الشجرة
        assert is_protected("/home/user/documents/report.txt") is False
        assert is_protected("/root") is True

    def test_normal_paths_free(self, tmp_path):
        assert is_protected(str(tmp_path / "a.txt")) is False
        assert is_protected("/tmp/something/else.txt") is False

    def test_traversal_normalized(self):
        """نقاط ../ تُطبع بالتسوية قبل المقارنة — /tmp/../etc = /etc داخل الشجرة"""
        assert is_protected("/tmp/../etc/passwd") is True

    def test_fail_safe_on_bad_input(self):
        """مسار فارغ أو نسبي (قاعدة غير معروفة) = محمي لا مفتوح"""
        assert is_protected("") is True
        assert is_protected("relative/path.txt") is True

    def test_env_extra_roots_both_prefixes(self, monkeypatch, tmp_path):
        """جذور إضافية من env — بالبادئتين INTELLIFILE_ وIFM_"""
        monkeypatch.setenv("INTELLIFILE_PROTECTED_PATHS", str(tmp_path))
        assert is_protected(tmp_path / "inner.docx") is True
        assert is_protected("/tmp/outside.txt") is False

        monkeypatch.setenv("INTELLIFILE_PROTECTED_PATHS", "")
        monkeypatch.setenv("IFM_PROTECTED_PATHS", str(tmp_path))
        assert is_protected(tmp_path / "inner.docx") is True


# ─── 3) لقطة الإعدادات ──────────────────────────────────────────────────────

class TestLoadSafetySettings:
    def test_defaults_without_env(self, monkeypatch):
        for var in ("INTELLIFILE_DRY_RUN", "IFM_DRY_RUN",
                    "INTELLIFILE_MAX_OPS_PER_BATCH", "IFM_MAX_OPS_PER_BATCH"):
            monkeypatch.delenv(var, raising=False)
        s = load_safety_settings()
        assert s.dry_run is False
        assert s.max_ops_per_batch == 500

    def test_intellifile_prefix_primary(self, monkeypatch):
        monkeypatch.setenv("INTELLIFILE_DRY_RUN", "1")
        monkeypatch.setenv("IFM_DRY_RUN", "true")
        assert load_safety_settings().dry_run is True

    def test_ifm_alias_fallback(self, monkeypatch):
        monkeypatch.delenv("INTELLIFILE_DRY_RUN", raising=False)
        monkeypatch.setenv("IFM_DRY_RUN", "true")
        assert load_safety_settings().dry_run is True

    def test_false_values(self, monkeypatch):
        monkeypatch.setenv("INTELLIFILE_DRY_RUN", "false")
        assert load_safety_settings().dry_run is False

    def test_corrupt_int_falls_back_graceful(self, monkeypatch):
        monkeypatch.setenv("INTELLIFILE_MAX_OPS_PER_BATCH", "abc")
        assert load_safety_settings().max_ops_per_batch == 500

    def test_custom_int(self, monkeypatch):
        monkeypatch.setenv("IFM_MAX_OPS_PER_BATCH", "3")
        assert load_safety_settings().max_ops_per_batch == 3


# ─── 4) الحواجز على الكائنات ────────────────────────────────────────────────

class TestGuards:
    def test_batch_size_guard(self):
        s = load_safety_settings()
        guard_batch_size(10, s)  # لا استثناء
        with pytest.raises(BatchTooLargeError) as ei:
            guard_batch_size(501, s)
        assert "501" in ei.value.detail

    def test_protected_planned_guard_rejects_first_hit(self):
        ops = [
            SimpleNamespace(file_path="/home/user/a.txt", target_path="/tmp/x/a.txt"),
            SimpleNamespace(file_path="/etc/shadow", target_path="/tmp/y"),
        ]
        with pytest.raises(ProtectedPathError) as ei:
            guard_protected_planned(ops)
        assert "/etc/shadow" in ei.value.detail

    def test_protected_destination_also_guarded(self):
        ops = [SimpleNamespace(file_path="/home/user/a.txt",
                               target_path="/var/data/a.txt")]
        with pytest.raises(ProtectedPathError):
            guard_protected_planned(ops)

    def test_protected_hits_reports_without_raising(self):
        ops = [
            SimpleNamespace(file_path="/home/user/a.txt", target_path="/tmp/x"),
            SimpleNamespace(file_path="/etc/shadow", target_path="/tmp/y"),
        ]
        assert protected_hits(ops) == ["/etc/shadow"]


# ─── 5) عبر API ─────────────────────────────────────────────────────────────

@pytest.fixture
def api_client(monkeypatch, tmp_path):
    """عميل اختبار: صندوق مسارات = المجلد المؤقت، بلا مصادقة، بلا حواجز بيئية"""
    for var in ("INTELLIFILE_DRY_RUN", "IFM_DRY_RUN",
                "INTELLIFILE_MAX_OPS_PER_BATCH", "IFM_MAX_OPS_PER_BATCH",
                "INTELLIFILE_PROTECTED_PATHS", "IFM_PROTECTED_PATHS"):
        monkeypatch.delenv(var, raising=False)
    monkeypatch.setenv("INTELLIFILE_ALLOWED_DIRS", str(tmp_path))
    monkeypatch.setattr(server, "_ALLOWED_DIRS", None)
    monkeypatch.setattr(server, "_API_KEY", "")
    return TestClient(server.create_app(), raise_server_exceptions=False)


def _make_docs(tmp_path: Path, names=("invoice.txt", "plain.txt")) -> Path:
    docs = tmp_path / "docs"
    docs.mkdir(exist_ok=True)
    (docs / names[0]).write_text("فاتورة رقم 250", encoding="utf-8")
    (docs / names[1]).write_text("نص عادي غير مطابق", encoding="utf-8")
    return docs


class TestSafetyApi:
    def test_dry_run_env_blocks_apply_but_reports(self, api_client, monkeypatch, tmp_path):
        """IFM_DRY_RUN=true → apply يعيد العدد ولا يحرك ملفًا واحدًا"""
        docs = _make_docs(tmp_path)
        monkeypatch.setenv("IFM_DRY_RUN", "true")
        r = api_client.post("/api/rules/apply", json=dict(
            RULES_PAYLOAD_BASE, folder_path=str(docs),
            approved_files=[str(docs / "invoice.txt")]))
        assert r.status_code == 200, r.text
        body = r.json()
        assert body["dry_run"] is True
        assert body["would_apply"] == 1  # invoice.txt فقط
        assert (docs / "invoice.txt").exists()          # لم يتحرك
        assert not (docs / "Invoices").exists()         # لا مجلد جديد

    def test_batch_too_large_rejected_with_contract(self, api_client, monkeypatch, tmp_path):
        """IFM_MAX_OPS_PER_BATCH=1 → دفعة بعنصرين تُرفض 422 بعقد الخطأ"""
        docs = tmp_path / "docs3"
        docs.mkdir()
        (docs / "invoice_a.txt").write_text("واحد", encoding="utf-8")
        (docs / "invoice_b.txt").write_text("اثنان", encoding="utf-8")
        monkeypatch.setenv("IFM_MAX_OPS_PER_BATCH", "1")
        r = api_client.post("/api/rules/apply", json=dict(
            RULES_PAYLOAD_BASE, folder_path=str(docs),
            approved_files=[str(docs / "invoice_a.txt"), str(docs / "invoice_b.txt")]))
        assert r.status_code == 422, r.text
        body = r.json()
        assert body["error"] == "batch_too_large"
        assert body["request_id"]          # المعالج الموحد يضيف request_id
        assert (docs / "invoice_a.txt").exists()   # لم يُنفَّذ شيء
        assert not (docs / "Invoices").exists()

    def test_protected_target_rejected_403(self, api_client, monkeypatch, tmp_path):
        """الوجهة داخل شجرة محمية (env إضافي) → 403 protected_path"""
        docs = tmp_path / "docs4"
        docs.mkdir()
        (docs / "invoice.txt").write_text("فاتورة", encoding="utf-8")
        monkeypatch.setenv("INTELLIFILE_PROTECTED_PATHS", str(docs / "Invoices"))
        r = api_client.post("/api/rules/apply", json=dict(
            RULES_PAYLOAD_BASE, folder_path=str(docs),
            approved_files=[str(docs / "invoice.txt")]))
        assert r.status_code == 403, r.text
        body = r.json()
        assert body["error"] == "protected_path"
        assert (docs / "invoice.txt").exists()
        assert not (docs / "Invoices").exists()

    def test_dry_run_endpoint_reports_protected_hits(self, api_client, monkeypatch, tmp_path):
        """dry-run للقراءة: لا يرفض — يبلّغ protected_hits"""
        docs = _make_docs(tmp_path)
        monkeypatch.setenv("INTELLIFILE_PROTECTED_PATHS", str(docs))
        r = api_client.post("/api/rules/dry-run", json=dict(
            RULES_PAYLOAD_BASE, folder_path=str(docs)))
        assert r.status_code == 200, r.text
        assert len(r.json()["protected_hits"]) >= 1

    def test_unhandled_error_returns_arabic_500(self, api_client, monkeypatch, tmp_path):
        """الجزء 7.2: انهيار داخلي → 500 JSON عربي لا traceback"""
        docs = _make_docs(tmp_path)

        def boom(self, directory, *, recursive=True):
            raise RuntimeError("انفجار داخلي مقصود للاختبار")

        monkeypatch.setattr("src.core.file_inventory.FileInventory.scan", boom)
        r = api_client.post("/api/rules/dry-run", json=dict(
            RULES_PAYLOAD_BASE, folder_path=str(docs)))
        assert r.status_code == 500, r.text
        body = r.json()
        assert body["error"] == "internal_error"
        assert body["request_id"]
        assert "غير متوقع" in body["message"]
