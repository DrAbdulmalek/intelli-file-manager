"""اختبارات شروط المحتوى الواعية (content_keywords مقابل document_text)

تغطي:
  - تقييم الشروط: contains / in / exists / بلا نص / عوامل غير معرّفة
  - دورة كاملة: dry_run → execute (نقل حقيقي عبر SafeMover) → undo-batch
  - المسار الحقيقي: FileInventory يستخرج النص من docx/xlsx/txt/pdf فعلية
  - مسارات API: /api/rules/dry-run + apply + undo-batch (TestClient)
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
from src.core.file_inventory import FileInventory  # noqa: E402
from src.core.rule_engine import RuleEngine  # noqa: E402
from src.core.rule_schemas import (  # noqa: E402
    Action,
    Condition,
    ConditionField,
    Rule,
    Ruleset,
)
from src.core.undo_log import UndoLog  # noqa: E402
from src.db.schemas import FileMetadata, FileRecord  # noqa: E402


# ─── مساعدات ────────────────────────────────────────────────────────────────

def _record(path, text: str = "", ext: str = ".txt", size: int = 100) -> FileRecord:
    """سجل ملف اصطناعي بنص مستخرَج اختياري (بلا قراءة قرص)

    ملاحظة: FileMetadata.extension يُخزَّن بلا نقطة (نمط FileInventory)
    """
    m = FileMetadata(
        file_name=Path(path).name,
        file_path=str(path),
        file_size=size,
        extension=ext.lstrip("."),
    )
    return FileRecord.from_metadata(metadata=m, document_text=text)


def _invoice_rule() -> Rule:
    """قاعدة فواتير واعية بالمحتوى: أي كلمة (فاتورة/invoice) داخل المستند"""
    return Rule(
        name="invoices-by-content",
        conditions=[
            Condition(
                field=ConditionField.CONTENT_KEYWORDS.value,
                op="in",
                value=["فاتورة", "invoice"],
            ),
            Condition(field="extension", op="in", value=["pdf", "docx", "txt"]),
        ],
        actions=[Action(type="move", target="Invoices")],
    )


def _engine(*rules: Rule) -> RuleEngine:
    return RuleEngine(Ruleset(name="test-rules", rules=list(rules)))


# ─── 1) تقييم الشروط على سجلات اصطناعية ────────────────────────────────────

class TestContentConditionEvaluation:
    def test_contains_arabic_keyword_matches(self, tmp_path):
        """كلمة مفتاحية عربية داخل النص → تطابق"""
        rec = _record(tmp_path / "a.txt", text="هذه فاتورة قديمة للسنة الماضية")
        plan = _engine(_invoice_rule()).dry_run([rec], base_dir=str(tmp_path))
        assert plan.total_actions == 1
        assert plan.planned_actions[0].rule_name == "invoices-by-content"

    def test_in_keywords_any_case_insensitive(self, tmp_path):
        """in = أي كلمة من القائمة، بلا حساسية لحالة الأحرف"""
        rule = Rule(
            name="kw",
            conditions=[Condition(field="content_keywords", op="in",
                                  value=["INVOICE", "فاتورة"])],
            actions=[Action(type="tag", value="inv")],
        )
        matched = _record(tmp_path / "b.txt", text="Total INVOICE amount 250")
        empty = _record(tmp_path / "c.txt", text="no keywords here")
        plan = _engine(rule).dry_run([matched, empty], base_dir=str(tmp_path))
        assert plan.total_actions == 1
        assert plan.planned_actions[0].file_path == str(matched.metadata.file_path)

    def test_no_text_never_matches_graceful(self, tmp_path):
        """بلا نص مستخرَج (ملف ثنائي/كبير/حساس) لا تطابق ولا استثناء"""
        rec = _record(tmp_path / "bin.docx", text="", ext=".docx")
        plan = _engine(_invoice_rule()).dry_run([rec], base_dir=str(tmp_path))
        assert plan.total_actions == 0
        assert plan.skipped_files[0]["reason"] == "no rule matched"

    def test_exists_requires_nonempty_text(self, tmp_path):
        """exists على content_keywords = وجود نص غير فارغ فقط"""
        rule = Rule(
            name="has-text",
            conditions=[Condition(field="content_keywords", op="exists")],
            actions=[Action(type="tag", value="has-text")],
        )
        with_text = _record(tmp_path / "d.txt", text="something")
        no_text = _record(tmp_path / "e.txt", text="")
        whitespace = _record(tmp_path / "f.txt", text="   ")
        plan = _engine(rule).dry_run([with_text, no_text, whitespace],
                                     base_dir=str(tmp_path))
        assert plan.total_actions == 1
        assert plan.planned_actions[0].file_path == str(with_text.metadata.file_path)

    def test_unsupported_op_no_match_no_exception(self, tmp_path):
        """العوامل الرقمية بلا معنى ضد نص المستند → False صامت"""
        rule = Rule(
            name="bad-op",
            conditions=[Condition(field="content_keywords", op="gt", value=5)],
            actions=[Action(type="tag", value="x")],
        )
        rec = _record(tmp_path / "g.txt", text="invoice here")
        plan = _engine(rule).dry_run([rec], base_dir=str(tmp_path))
        assert plan.total_actions == 0

    def test_extension_condition_still_and_logic(self, tmp_path):
        """AND: كلمة المحتوى موجودة لكن الامتداد غير مسموح → لا تطابق"""
        rec = _record(tmp_path / "h.jpg", text="invoice", ext=".jpg")
        plan = _engine(_invoice_rule()).dry_run([rec], base_dir=str(tmp_path))
        assert plan.total_actions == 0


# ─── 2) دورة كاملة على القرص: dry_run → execute → undo-batch ───────────────

class TestExecuteAndUndoBatch:
    def test_move_then_undo_batch_restores(self, tmp_path):
        """تنفيذ نقل حقيقي عبر SafeMover ثم تراجع دفعة كاملة يعيد الملف"""
        src_dir = tmp_path / "docs"
        src_dir.mkdir()
        (src_dir / "invoice.txt").write_text("فاتورة رقم 250 من الشركة", encoding="utf-8")
        (src_dir / "notes.txt").write_text("ملاحظات عادية لا علاقة لها", encoding="utf-8")

        inventory = FileInventory()
        records = inventory.scan_directory(str(src_dir))
        plan = _engine(_invoice_rule()).dry_run(records, base_dir=str(src_dir))
        assert plan.total_actions == 1
        assert plan.planned_actions[0].file_name == "invoice.txt"

        undo_log_path = tmp_path / ".ifm_undo.json"
        entries = _engine(_invoice_rule()).execute(
            plan,
            undo_log_path=str(undo_log_path),
            batch_id="b1",
        )
        assert len(entries) == 1
        moved = src_dir / "Invoices" / "invoice.txt"
        assert moved.exists() and not (src_dir / "invoice.txt").exists()

        # التراجع: الدفعة كاملة تعيد الملف لمكانه الأصلي
        log = UndoLog(str(undo_log_path))
        log.load()
        result = log.rollback_batch("b1")
        assert result["batch_id"] == "b1"
        assert len(result["rolled_back"]) == 1
        assert (src_dir / "invoice.txt").exists() and not moved.exists()


# ─── 3) المسار الحقيقي: استخراج المحتوى من ملفات فعلية ─────────────────────

class TestRealFilesThroughInventory:
    def test_docx_xlsx_txt_extracted_and_matched(self, real_doc_dir):
        """docx/xlsx/txt حقيقية → نص مستخرَج → قاعدة المحتوى تطابق الصحيح"""
        inventory = FileInventory()
        records = inventory.scan_directory(str(real_doc_dir))
        by_name = {r.metadata.file_name: r for r in records}

        # docx حقيقي يحتوي "فقرة عربية تجريبية"
        rule_docx = Rule(
            name="arabic-docx",
            conditions=[
                Condition(field="content_keywords", op="contains",
                          value="فقرة عربية"),
                Condition(field="extension", op="eq", value="docx"),
            ],
            actions=[Action(type="tag", value="ar-doc")],
        )
        plan = _engine(rule_docx).dry_run(list(records),
                                          base_dir=str(real_doc_dir))
        assert plan.total_actions == 1
        assert plan.planned_actions[0].file_name == "document.docx"
        # النص استُخرج فعلًا من الملف لا من اختراع
        assert "فقرة عربية" in by_name["document.docx"].document_text

        # xlsx حقيقية تحتوي "Book" في خلية
        rule_xlsx = Rule(
            name="book-xlsx",
            conditions=[
                Condition(field="content_keywords", op="contains", value="Book"),
                Condition(field="extension", op="eq", value="xlsx"),
            ],
            actions=[Action(type="tag", value="book")],
        )
        plan2 = _engine(rule_xlsx).dry_run(list(records),
                                           base_dir=str(real_doc_dir))
        assert plan2.total_actions == 1
        assert plan2.planned_actions[0].file_name == "spreadsheet.xlsx"

        # txt عادي
        rule_txt = Rule(
            name="notes-txt",
            conditions=[
                Condition(field="content_keywords", op="contains",
                          value="This is a test note"),
            ],
            actions=[Action(type="tag", value="notes")],
        )
        plan3 = _engine(rule_txt).dry_run(list(records),
                                          base_dir=str(real_doc_dir))
        matched_names = {a.file_name for a in plan3.planned_actions}
        assert matched_names == {"notes.txt", "notes_copy.txt"}

    def test_pdf_real_or_graceful(self, real_doc_dir):
        """PDF: إن استُخرج نصه (reportlab متاح) فالقاعدة تطابق؛
        وإلا تدهور رشيق — بلا استثناء ولا فشل كاذب"""
        inventory = FileInventory()
        records = inventory.scan_directory(str(real_doc_dir))
        pdf_records = [r for r in records if r.metadata.extension == "pdf"]
        assert len(pdf_records) == 1
        rule = Rule(
            name="pdf-hello",
            conditions=[
                Condition(field="content_keywords", op="contains",
                          value="Hello from PDF"),
                Condition(field="extension", op="eq", value="pdf"),
            ],
            actions=[Action(type="tag", value="pdf-tag")],
        )
        plan = _engine(rule).dry_run(pdf_records, base_dir=str(real_doc_dir))
        if pdf_records[0].document_text.strip():
            assert plan.total_actions == 1
        else:
            assert plan.total_actions == 0  # لا نص → لا تطابق، لا استثناء

    def test_junk_file_never_blocks_scan(self, real_doc_dir):
        """ملف تالف بامتداد مدعوم لا يكسر المسح ولا القواعد"""
        (real_doc_dir / "corrupt.docx").write_bytes(b"PK fake docx bytes")
        inventory = FileInventory()
        records = inventory.scan_directory(str(real_doc_dir))
        plan = _engine(_invoice_rule()).dry_run(list(records),
                                                base_dir=str(real_doc_dir))
        assert plan is not None  # المسح والتقييم اكتملا بلا استثناء


# ─── 4) مسارات API ──────────────────────────────────────────────────────────

@pytest.fixture
def api_client(monkeypatch, tmp_path):
    """عميل اختبار مع صندوق مسارات محدود بالمجلد المؤقت"""
    monkeypatch.setenv("INTELLIFILE_ALLOWED_DIRS", str(tmp_path))
    monkeypatch.setattr(server, "_ALLOWED_DIRS", None)
    monkeypatch.setattr(server, "_API_KEY", "")  # لا مصادقة في الاختبار
    return TestClient(server.create_app(), raise_server_exceptions=False)


RULES_PAYLOAD = {
    "folder_path": "SET_LATER",
    "ruleset_name": "api-test",
    "rules": [{
        "name": "api-invoices",
        "conditions": [
            {"field": "content_keywords", "op": "in", "value": ["فاتورة", "invoice"]},
        ],
        "actions": [{"type": "move", "target": "Invoices"}],
    }],
}


class TestRulesApi:
    def test_dry_run_apply_undo_roundtrip(self, api_client, tmp_path):
        """المسار الكامل عبر API: معاينة → تنفيذ → تراجع دفعة"""
        docs = tmp_path / "docs"
        docs.mkdir()
        (docs / "invoice.txt").write_text("فاتورة تجريبية", encoding="utf-8")
        (docs / "plain.txt").write_text("نص عادي", encoding="utf-8")

        payload = dict(RULES_PAYLOAD, folder_path=str(docs))
        r = api_client.post("/api/rules/dry-run", json=payload)
        assert r.status_code == 200, r.text
        body = r.json()
        assert body["total_records"] == 2
        planned = body["plan"]["planned_actions"]
        assert len(planned) == 1
        assert planned[0]["file_name"] == "invoice.txt"

        # apply مع موافقة على الملف المطابق فقط
        undo_log = tmp_path / ".undo.json"
        r2 = api_client.post("/api/rules/apply", json=dict(
            payload, undo_log_path=str(undo_log),
            approved_files=[planned[0]["file_path"]],
        ))
        assert r2.status_code == 200, r2.text
        apply_body = r2.json()
        assert apply_body["applied"] == 1
        batch_id = apply_body["batch_id"]
        assert batch_id
        assert (docs / "Invoices" / "invoice.txt").exists()

        # undo-batch يعيد كل شيء
        r3 = api_client.post("/api/rules/undo-batch", json={
            "batch_id": batch_id, "undo_log_path": str(undo_log),
        })
        assert r3.status_code == 200, r3.text
        assert len(r3.json()["rolled_back"]) == 1
        assert (docs / "invoice.txt").exists()
        assert not (docs / "Invoices" / "invoice.txt").exists()

    def test_apply_without_approval_is_rejected(self, api_client, tmp_path):
        """غياب approved_files يرفض الطلب ولا ينفّذ أي ملف"""
        docs = tmp_path / "docs2"
        docs.mkdir()
        (docs / "a.txt").write_text("invoice one", encoding="utf-8")
        payload = dict(RULES_PAYLOAD, folder_path=str(docs))
        r = api_client.post("/api/rules/apply", json=payload)
        assert r.status_code == 422, r.text
        assert (docs / "a.txt").exists()
        assert not (docs / "Invoices").exists()

    def test_apply_unplanned_approval_is_rejected(self, api_client, tmp_path):
        """الموافقة على مسار غير موجود في الخطة الحالية تُرفض بالكامل"""
        docs = tmp_path / "docs-unplanned"
        docs.mkdir()
        (docs / "invoice.txt").write_text("invoice one", encoding="utf-8")
        payload = dict(
            RULES_PAYLOAD,
            folder_path=str(docs),
            approved_files=[str(docs / "not-planned.txt")],
        )
        r = api_client.post("/api/rules/apply", json=payload)
        assert r.status_code == 400, r.text
        assert (docs / "invoice.txt").exists()
        assert not (docs / "Invoices").exists()

    def test_apply_duplicate_approvals_are_rejected(self, api_client, tmp_path):
        """المسار الموافق عليه مرتين لا يُفسَّر كموافقة مختلفة"""
        docs = tmp_path / "docs-duplicate"
        docs.mkdir()
        (docs / "invoice.txt").write_text("invoice one", encoding="utf-8")
        approved = str(docs / "invoice.txt")
        payload = dict(
            RULES_PAYLOAD,
            folder_path=str(docs),
            approved_files=[approved, approved],
        )
        r = api_client.post("/api/rules/apply", json=payload)
        assert r.status_code == 422, r.text
        assert (docs / "invoice.txt").exists()
        assert not (docs / "Invoices").exists()

    def test_path_outside_sandbox_rejected(self, api_client, tmp_path):
        """مسار خارج الصندوق → 403"""
        payload = dict(RULES_PAYLOAD, folder_path="/etc")
        r = api_client.post("/api/rules/dry-run", json=payload)
        assert r.status_code == 403

    def test_invalid_rule_rejected(self, api_client, tmp_path):
        """قاعدة مشوهة → 400 بلا انهيار"""
        docs = tmp_path / "docs3"
        docs.mkdir()
        payload = dict(RULES_PAYLOAD, folder_path=str(docs),
                       rules=[{"name": "bad", "conditions": [{"op": "eq"}],
                               "actions": []}])
        r = api_client.post("/api/rules/dry-run", json=payload)
        assert r.status_code == 400

    def test_empty_approval_list_is_rejected(self, api_client, tmp_path):
        """قائمة الموافقات الفارغة مرفوضة قبل أي مسح أو تنفيذ"""
        docs = tmp_path / "docs4"
        docs.mkdir()
        (docs / "a.txt").write_text("invoice one", encoding="utf-8")
        payload = dict(RULES_PAYLOAD, folder_path=str(docs))
        r = api_client.post("/api/rules/apply", json=dict(payload, approved_files=[]))
        assert r.status_code == 422, r.text
        assert (docs / "a.txt").exists()
        assert not (docs / "Invoices").exists()
