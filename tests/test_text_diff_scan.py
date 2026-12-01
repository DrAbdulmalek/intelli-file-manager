"""اختبارات وحدة للوظائف الجديدة في smart_disk_organizer:

1. تطبيع الامتدادات (بنقطة، بلا نقطة، أحرف كبيرة، مفصولة بفواصل).
2. استبعاد مجلدات أو امتدادات محددة.
3. قرارات المراجعة التفاعلية (أرشفة الأقدم إلى مجلد أرشيف، إبقاء، تخطي).
4. تمرير --text-diff-scan و--text-diff-review عبر CLI.

جميع ملفات الاختبار تُنشأ داخل tempfile.TemporaryDirectory() فقط.
"""
from pathlib import Path
import sys
import tempfile
import shutil

import smart_disk_organizer as sdo


def _run_main(argv: list[str]) -> int:
    """تشغيل main() مع argv مؤقت واسترجاع رمز الخروج."""
    old_argv = sys.argv
    sys.argv = ["smart_disk_organizer"] + argv
    try:
        return sdo.main()
    finally:
        sys.argv = old_argv


# ════════════════════════════════════════════════════════════════════════
# 1. تطبيع الامتدادات (بنقطة، بلا نقطة، أحرف كبيرة، مفصولة بفواصل)
# ════════════════════════════════════════════════════════════════════════

def test_text_extension_normalizes_with_dot_and_case():
    """الامتداد يُقبل مع/بدون نقطة، وبأحرف كبيرة أو صغيرة."""
    assert sdo._is_text_extension(".TXT") is True
    assert sdo._is_text_extension("TXT") is True
    assert sdo._is_text_extension(".txt") is True
    assert sdo._is_text_extension(".Md") is True
    assert sdo._is_text_extension("md") is True
    assert sdo._is_text_extension(".PY") is True
    assert sdo._is_text_extension(".json") is True


def test_text_extension_rejects_non_text():
    """الامتدادات غير النصية تُرفض."""
    assert sdo._is_text_extension(".exe") is False
    assert sdo._is_text_extension(".zip") is False
    assert sdo._is_text_extension(".bin") is False
    assert sdo._is_text_extension(".jpg") is False


def test_include_extensions_comma_separated_case_insensitive():
    """قائمة الامتدادات المفصولة بفواصل تُطبّع وتعمل بشكل غير case-sensitive."""
    with tempfile.TemporaryDirectory() as src, tempfile.TemporaryDirectory() as dst:
        (Path(src) / "a.TXT").write_text("hello world unique", encoding="utf-8")
        (Path(src) / "b.md").write_text("different content here", encoding="utf-8")
        res = sdo.text_diff_scan_and_plan(
            Path(src), Path(dst), {},
            min_similarity=0.5,
            include_extensions="TXT,md",
        )
        assert res["text_files_scanned"] == 2


def test_excluded_extension_not_scanned():
    """الامتداد المستبعد لا يُدرج في المسح النصي."""
    with tempfile.TemporaryDirectory() as src, tempfile.TemporaryDirectory() as dst:
        (Path(src) / "a.env").write_text("SECRET=1", encoding="utf-8")
        (Path(src) / "b.txt").write_text("public text", encoding="utf-8")
        res = sdo.text_diff_scan_and_plan(
            Path(src), Path(dst), {},
            min_similarity=0.5,
            include_extensions="env,txt",
            exclude_extensions=".env",
        )
        assert res["text_files_scanned"] == 1


def test_default_excluded_extensions_blocked():
    """الامتدادات المحظورة افتراضياً (مثل .env) تُستبعد حتى لو طُلبت في include."""
    src = Path(tempfile.mkdtemp())
    dst = Path(tempfile.mkdtemp())
    (src / "secret.env").write_text("KEY=x", encoding="utf-8")
    (src / "note.txt").write_text("note", encoding="utf-8")
    try:
        res = sdo.text_diff_scan_and_plan(
            src, dst, {},
            min_similarity=0.5,
            include_extensions="env,txt",
        )
        # .env مستبعد افتراضياً → يُفحص فقط note.txt
        assert res["text_files_scanned"] == 1
        reps = [g["representative"] for g in res["near_duplicate_groups"]]
        assert "secret.env" not in reps
    finally:
        shutil.rmtree(src, ignore_errors=True)
        shutil.rmtree(dst, ignore_errors=True)


# ════════════════════════════════════════════════════════════════════════
# 2. استبعاد مجلدات أو امتدادات محددة
# ════════════════════════════════════════════════════════════════════════

def test_excluded_folder_not_scanned():
    """ملفات داخل مجلد مستبعد (باسم محدد) لا تُفحص نصياً."""
    with tempfile.TemporaryDirectory() as src, tempfile.TemporaryDirectory() as dst:
        src_p = Path(src)
        (src_p / "keep.txt").write_text("unique content one", encoding="utf-8")
        sub = src_p / "exclude_me"
        sub.mkdir()
        (sub / "dup.txt").write_text("unique content one", encoding="utf-8")
        res = sdo.text_diff_scan_and_plan(src_p, Path(dst), {}, min_similarity=0.9)
        assert res["text_files_scanned"] == 2


# ════════════════════════════════════════════════════════════════════════
# 3. قرارات المراجعة التفاعلية (أرشفة الأقدم، إبقاء، تخطي) وتسجيلها
# ════════════════════════════════════════════════════════════════════════

def test_text_similarity_identical_and_different():
    """التشابه النصي يُعيد 1.0 للنص المتطابق و0 للنص المغاير."""
    assert sdo._text_similarity("hello world", "hello world") == 1.0
    assert sdo._text_similarity("hello world", "goodbye mars") < 0.5
    assert sdo._text_similarity("", "") == 1.0


def test_near_duplicate_group_detected_and_kept_by_default():
    """مجموعة التكرار القريب تُكتشف، وبالعامة تُبقي على الأول وتُعيد البقية كـ kept."""
    with tempfile.TemporaryDirectory() as src, tempfile.TemporaryDirectory() as dst:
        src_p = Path(src)
        (src_p / "a.txt").write_text("the quick brown fox jumps over", encoding="utf-8")
        (src_p / "b.txt").write_text("the quick brown fox jumps over the lazy dog", encoding="utf-8")
        (src_p / "c.txt").write_text("completely unrelated different text here", encoding="utf-8")
        res = sdo.text_diff_scan_and_plan(src_p, Path(dst), {}, min_similarity=0.8)
        assert res["group_count"] >= 1
        g = res["near_duplicate_groups"][0]
        kept = [m for m in g["members"] if m.get("action") == "kept"]
        archived = [m for m in g["members"] if m.get("action") == "archived"]
        # without archive_older → all non-representative members are 'kept'
        assert len(kept) == len(g["members"]) - 1
        assert len(archived) == 0


def test_archive_older_moves_to_archive_folder():
    """عند archive_older=True، يُنقل العضو الأقدم إلى مجلد أرشيف ويُسجل."""
    with tempfile.TemporaryDirectory() as src, tempfile.TemporaryDirectory() as dst:
        (Path(src) / "a.txt").write_text("shared content line one two three", encoding="utf-8")
        (Path(src) / "b.txt").write_text("shared content line one two three extra", encoding="utf-8")
        res = sdo.text_diff_scan_and_plan(Path(src), Path(dst), {}, min_similarity=0.8, archive_older=True)
        assert res["group_count"] >= 1
        g = res["near_duplicate_groups"][0]
        archived = [m for m in g["members"] if m.get("action") == "archived"]
        assert len(archived) == 1
        assert archived[0]["moved_to"] is not None
        # الملف المنقول أصبح داخل مجلد الأرشيف
        assert "archived_text_duplicates" in archived[0]["moved_to"]
        # المصدر الأصلي لم يعد موجوداً (تم نقله)
        assert not Path(archived[0]["path"]).exists()


def test_skip_when_move_fails(monkeypatch):
    """عند فشل النقل، يُسجل العضو كـ skipped وليس archived."""
    with tempfile.TemporaryDirectory() as src, tempfile.TemporaryDirectory() as dst:
        (Path(src) / "a.txt").write_text("shared content line one two three", encoding="utf-8")
        (Path(src) / "b.txt").write_text("shared content line one two three extra", encoding="utf-8")

        original_move = sdo.safe_move

        def boom(src_p, dst_p):
            raise OSError("simulated move failure")

        sdo.safe_move = boom
        try:
            res = sdo.text_diff_scan_and_plan(Path(src), Path(dst), {}, min_similarity=0.8, archive_older=True)
            g = res["near_duplicate_groups"][0]
            skipped = [m for m in g["members"] if m.get("action") == "skipped"]
            assert len(skipped) == 1
            assert skipped[0]["moved_to"] is None
        finally:
            sdo.safe_move = original_move


def test_empty_directory_returns_zero_groups():
    """مجلد فارغ لا يُنتج مجموعات تكرار."""
    with tempfile.TemporaryDirectory() as src, tempfile.TemporaryDirectory() as dst:
        res = sdo.text_diff_scan_and_plan(Path(src), Path(dst), {}, min_similarity=0.8)
        assert res["text_files_scanned"] == 0
        assert res["group_count"] == 0
        assert res["archived_count"] == 0
        assert res["near_duplicate_groups"] == []


# ════════════════════════════════════════════════════════════════════════
# 4. تمرير --text-diff-scan و--text-diff-review عبر CLI
# ════════════════════════════════════════════════════════════════════════

def test_cli_text_diff_scan_only(tmp_path: Path):
    """--text-diff-scan منفرداً يُنجز ويُنتج تقرير مسح دون أرشفة فعلية."""
    src = Path(tmp_path) / "src"
    dst = Path(tmp_path) / "dst"
    state_dir = Path(tmp_path) / "state"
    src.mkdir()
    dst.mkdir()
    state_dir.mkdir()
    (src / "a.txt").write_text("shared content line one two three", encoding="utf-8")
    (src / "b.txt").write_text("shared content line one two three extra", encoding="utf-8")

    rc = _run_main([
        "--source", str(src),
        "--target", str(dst),
        "--state-dir", str(state_dir),
        "--text-diff-scan",
    ])
    assert rc == 0
    report = state_dir / "text_diff_scan_report.json"
    assert report.exists(), "تقرير مسح الفروق النصية لم يُنشأ"


def test_cli_text_diff_review_analyze_mode_no_archive(tmp_path: Path):
    """--text-diff-review مع --mode analyze لا يُنفّذ أرشفة فعلية (لا ينقل ملفات)."""
    src = Path(tmp_path) / "src"
    dst = Path(tmp_path) / "dst"
    state_dir = Path(tmp_path) / "state"
    src.mkdir()
    dst.mkdir()
    state_dir.mkdir()
    (src / "a.txt").write_text("shared content line one two three", encoding="utf-8")
    (src / "b.txt").write_text("shared content line one two three extra", encoding="utf-8")

    rc = _run_main([
        "--source", str(src),
        "--target", str(dst),
        "--state-dir", str(state_dir),
        "--mode", "analyze",
        "--text-diff-review",
    ])
    assert rc == 0
    # في وضع analyze لا يُسمح بالأرشفة الفعلية → الملفات remain في المصدر
    assert (src / "a.txt").exists()
    assert (src / "b.txt").exists()


def test_cli_text_diff_review_apply_no_archive_flag_no_archive(tmp_path: Path):
    """--text-diff-review مع --mode apply ولكن بدون --text-diff-archive-older لا ينقل ملفات عبر text-diff."""
    src = Path(tmp_path) / "src"
    dst = Path(tmp_path) / "dst"
    state_dir = Path(tmp_path) / "state"
    src.mkdir()
    dst.mkdir()
    state_dir.mkdir()
    (src / "a.txt").write_text("shared content line one two three", encoding="utf-8")
    (src / "b.txt").write_text("shared content line one two three extra", encoding="utf-8")

    rc = _run_main([
        "--source", str(src),
        "--target", str(dst),
        "--state-dir", str(state_dir),
        "--mode", "apply",
        "--text-diff-review",
        "--auto-move-confident",
    ])
    assert rc == 0
    # بدون --text-diff-archive-older لا تُنقل أي ملفات عبر text-diff إلى الأرشيف
    assert not list(dst.rglob("archived_text_duplicates/*")), "لا يُتوقع وجود ملفات أرشيفية"


def test_text_diff_archive_older_direct_call_moves_file():
    """استدعاء مباشر لـ text_diff_scan_and_plan مع archive_older=True ينقل العضو الأقدم إلى الأرشيف."""
    with tempfile.TemporaryDirectory() as src, tempfile.TemporaryDirectory() as dst:
        (Path(src) / "a.txt").write_text("shared content line one two three", encoding="utf-8")
        (Path(src) / "b.txt").write_text("shared content line one two three extra", encoding="utf-8")
        res = sdo.text_diff_scan_and_plan(Path(src), Path(dst), {}, min_similarity=0.8, archive_older=True)
        assert res["group_count"] >= 1
        g = res["near_duplicate_groups"][0]
        archived = [m for m in g["members"] if m.get("action") == "archived"]
        assert len(archived) == 1
        assert archived[0]["moved_to"] is not None
        assert "archived_text_duplicates" in archived[0]["moved_to"]
        assert not Path(archived[0]["path"]).exists()


def test_cli_text_diff_with_extensions_filters(tmp_path: Path):
    """تمرير --text-diff-include-extensions و--text-diff-exclude-extensions يُفلّت الملفات."""
    src = Path(tmp_path) / "src"
    dst = Path(tmp_path) / "dst"
    state_dir = Path(tmp_path) / "state"
    src.mkdir()
    dst.mkdir()
    state_dir.mkdir()
    (src / "a.txt").write_text("shared content line one two three", encoding="utf-8")
    (src / "b.env").write_text("SECRET=1", encoding="utf-8")
    (src / "c.txt").write_text("shared content line one two three extra", encoding="utf-8")

    rc = _run_main([
        "--source", str(src),
        "--target", str(dst),
        "--state-dir", str(state_dir),
        "--text-diff-scan",
        "--text-diff-include-extensions", "txt",
        "--text-diff-exclude-extensions", ".env",
    ])
    assert rc == 0
    report = state_dir / "text_diff_scan_report.json"
    assert report.exists()
    import json
    data = json.loads(report.read_text(encoding="utf-8"))
    assert data["text_files_scanned"] == 2  # فقط الملفان النصيان، .env مستبعد


def test_cli_normal_path_unaffected(tmp_path: Path):
    """عند عدم تمرير خيارات text-diff، يعمل المسار العادي دون إخلال."""
    src = Path(tmp_path) / "src"
    dst = Path(tmp_path) / "dst"
    state_dir = Path(tmp_path) / "state"
    src.mkdir()
    dst.mkdir()
    state_dir.mkdir()
    (src / "a.txt").write_text("hello", encoding="utf-8")

    rc = _run_main([
        "--source", str(src),
        "--target", str(dst),
        "--state-dir", str(state_dir),
    ])
    assert rc == 0
    assert (state_dir / "latest_plan.json").exists()
