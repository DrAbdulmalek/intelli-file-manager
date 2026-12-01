# [مستخرج من محادثة Gemini بتاريخ 2026-12-01 — كود مرجعي غير مُختبَر
# راجعه وشغّل اختباراته على عينة صغيرة قبل أي استخدام إنتاجي.

from pathlib import Path
import sys
import tempfile
import unittest

# تأكد من أن مجلد المشروع موجود في sys.path عند تشغيل الاختبارات مباشرة
PROJECT_DIR = Path(__file__).resolve().parent
if str(PROJECT_DIR) not in sys.path:
    sys.path.insert(0, str(PROJECT_DIR))

from cli import undo_from_journal
from core import PlannedAction, apply_plan, plan_organization, resolve_safe_path


class TestIntelliFileManagerCoreAndUndo(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp_dir_obj = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp_dir_obj.name).resolve()
        self.journal = self.root / ".intelli_file_journal.jsonl"

    def tearDown(self) -> None:
        self.tmp_dir_obj.cleanup()

    def test_resolve_safe_path_blocks_traversal_and_escaping_symlink(self) -> None:
        inside_file = self.root / "notes.txt"
        inside_file.write_text("hello", encoding="utf-8")
        self.assertEqual(resolve_safe_path(self.root, inside_file), inside_file.resolve())

        # محاولة خروج بـ .. خارج root_dir
        escaped = self.root.parent / "outside.txt"
        escaped.write_text("secret", encoding="utf-8")
        with self.assertRaises(PermissionError):
            resolve_safe_path(self.root, escaped)

        # محاولة خروج عبر symlink يشير إلى خارج root_dir
        evil_link = self.root / "evil_link.txt"
        try:
            evil_link.symlink_to(escaped)
        except (OSError, NotImplementedError):
            self.skipTest("النظام الحالي لا يدعم إنشاء symlink في بيئة الاختبار.")

        with self.assertRaises(PermissionError):
            resolve_safe_path(self.root, evil_link)

    def test_plan_and_apply_dry_run_then_real_apply_with_dedup(self) -> None:
        doc1 = self.root / "report.pdf"
        doc2_dup = self.root / "report_copy.pdf"
        img1 = self.root / "scan.png"
        doc1.write_bytes(b"%PDF-1.4 identical content")
        doc2_dup.write_bytes(b"%PDF-1.4 identical content")
        img1.write_bytes(b"\x89PNG\r\n\x1a\nfake_png")

        plan = plan_organization(self.root, avoid_duplicates=True)
        self.assertEqual(len(plan), 3)

        # 1. معاينة Dry-Run: يجب ألا يُنقل أي ملف ولا يُنشأ ملف السجل
        dry_res = apply_plan(self.root, plan, self.journal, dry_run=True)
        self.assertTrue(dry_res["dry_run"])
        self.assertEqual(dry_res["executed_count"], 3)
        self.assertTrue(doc1.exists())
        self.assertTrue(doc2_dup.exists())
        self.assertTrue(img1.exists())
        self.assertFalse(self.journal.exists())

        # 2. تنفيذ فعلي: يُنقل report.pdf إلى documents والمكرر إلى _duplicates والصور إلى images_scans
        real_res = apply_plan(self.root, plan, self.journal, dry_run=False)
        self.assertFalse(real_res["dry_run"])
        self.assertEqual(real_res["executed_count"], 3)
        self.assertTrue((self.root / "documents" / "report.pdf").exists())
        self.assertTrue((self.root / "_duplicates" / "report_copy.pdf").exists())
        self.assertTrue((self.root / "images_scans" / "scan.png").exists())
        self.assertTrue(self.journal.exists())

    def test_apply_plan_avoids_overwriting_existing_destination(self) -> None:
        # إنشاء ملف موجود مسبقاً في الوجهة بنفس الاسم
        existing_dest = self.root / "documents" / "notes.txt"
        existing_dest.parent.mkdir(parents=True, exist_ok=True)
        existing_dest.write_text("KEEP_EXISTING", encoding="utf-8")

        incoming = self.root / "notes.txt"
        incoming.write_text("NEW_INCOMING", encoding="utf-8")

        plan = [
            PlannedAction(
                action="move",
                src=str(incoming),
                dst=str(existing_dest),
                reason="category:documents",
            )
        ]

        res = apply_plan(self.root, plan, self.journal, dry_run=False)
        self.assertEqual(res["executed_count"], 1)

        # الملف الأصلي في الوجهة لم يُستبدل، وتم إنشاء ملف مرقّم notes_1.txt
        self.assertEqual(existing_dest.read_text(encoding="utf-8"), "KEEP_EXISTING")
        renamed_dest = self.root / "documents" / "notes_1.txt"
        self.assertTrue(renamed_dest.exists())
        self.assertEqual(renamed_dest.read_text(encoding="utf-8"), "NEW_INCOMING")

    def test_undo_from_journal_restores_files_and_avoids_overwrite(self) -> None:
        f1 = self.root / "a.txt"
        f2 = self.root / "b.txt"
        f1.write_text("content_a", encoding="utf-8")
        f2.write_text("content_b", encoding="utf-8")

        plan = plan_organization(self.root, avoid_duplicates=False)
        apply_plan(self.root, plan, self.journal, dry_run=False)
        self.assertFalse(f1.exists())
        self.assertFalse(f2.exists())

        # وضع ملف جديد بنفس الاسم a.txt في الجذر قبل التراجع لاختبار منع الكتابة فوقه
        f1.write_text("BLOCKER_A", encoding="utf-8")

        # معاينة التراجع أولاً
        undo_dry = undo_from_journal(self.root, self.journal, dry_run=True)
        self.assertEqual(undo_dry["restored_count"], 2)
        self.assertEqual(f1.read_text(encoding="utf-8"), "BLOCKER_A")

        # تنفيذ التراجع فعلياً
        undo_real = undo_from_journal(self.root, self.journal, dry_run=False)
        self.assertEqual(undo_real["restored_count"], 2)

        # b.txt عاد إلى مكانه الأصلي، و a.txt المرجَع حُفظ باسم a_restored_1.txt دون إتلاف BLOCKER_A
        self.assertEqual(f1.read_text(encoding="utf-8"), "BLOCKER_A")
        self.assertEqual((self.root / "a_restored_1.txt").read_text(encoding="utf-8"), "content_a")
        self.assertEqual(f2.read_text(encoding="utf-8"), "content_b")

    def test_undo_rejects_escaped_paths_in_journal(self) -> None:
        outside_file = self.root.parent / "victim.txt"
        outside_file.write_text("DO_NOT_TOUCH", encoding="utf-8")

        # حقن سجل يخرج خارج root_dir
        malicious_line = (
            '{"dry_run": false, "action": "move", '
            f'"src": "{outside_file}", "dst": "{outside_file}"}}\n'
        )
        self.journal.write_text(malicious_line, encoding="utf-8")

        res = undo_from_journal(self.root, self.journal, dry_run=False)
        self.assertEqual(res["restored_count"], 0)
        self.assertEqual(res["skipped_count"], 1)
        self.assertEqual(outside_file.read_text(encoding="utf-8"), "DO_NOT_TOUCH")


if __name__ == "__main__":
    unittest.main(verbosity=2)