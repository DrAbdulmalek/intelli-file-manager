# [مستخرج من محادثة Gemini بتاريخ 2026-12-01 — كود مرجعي غير مُختبَر
# راجعه وشغّل اختباراته على عينة صغيرة قبل أي استخدام إنتاجي.

import argparse
from dataclasses import asdict
from datetime import datetime, timezone
import json
from pathlib import Path
import shutil
import sys

# إذا وضعت cli.py داخل حزمة أو مجلد فرعي، عدّل الاستيراد ليطابق موقع core.py لديك
from core import PlannedAction, apply_plan, plan_organization, resolve_safe_path


def _unique_destination_path(target_path: Path) -> Path:
    """إرجاع مسار غير مستخدم إذا كان الهدف موجوداً مسبقاً لتفادي الكتابة فوقه."""
    if not target_path.exists():
        return target_path
    stem = target_path.stem
    suffix = target_path.suffix
    counter = 1
    candidate = target_path
    while candidate.exists():
        candidate = target_path.with_name(f"{stem}_restored_{counter}{suffix}")
        counter += 1
    return candidate


def undo_from_journal(
    root_dir: Path,
    journal_path: Path,
    dry_run: bool = True,
) -> dict:
    """
    قراءة سجل العمليات JSONL وإعادة الملفات المنقولة إلى مواقعها الأصلية بأمان.
    يستبعد العمليات التي كانت dry_run=True أو غير الموثقة في السجل.
    """
    safe_root = root_dir.resolve()
    safe_journal = resolve_safe_path(safe_root, journal_path)

    if not safe_journal.exists():
        raise FileNotFoundError(f"ملف السجل غير موجود: {safe_journal}")

    records: list[dict] = []
    with safe_journal.open("r", encoding="utf-8") as jf:
        for line_no, raw_line in enumerate(jf, start=1):
            line = raw_line.strip()
            if not line:
                continue
            try:
                rec = json.loads(line)
            except json.JSONDecodeError as exc:
                raise ValueError(f"سطر JSON غير صالح في السجل (السطر {line_no}): {exc}") from exc

            if not isinstance(rec, dict) or rec.get("dry_run") is True:
                continue
            if rec.get("action") != "move":
                continue
            records.append(rec)

    # نعكس ترتيب العمليات المنفذة لإرجاعها من الأحدث إلى الأقدم
    restored: list[dict] = []
    skipped: list[dict] = []
    undo_log_entries: list[dict] = []

    for rec in reversed(records):
        src_raw = rec.get("src")
        dst_raw = rec.get("dst")
        if not src_raw or not dst_raw:
            skipped.append({"record": rec, "error": "missing_src_or_dst"})
            continue

        try:
            original_path = resolve_safe_path(safe_root, Path(str(src_raw)))
            current_path = resolve_safe_path(safe_root, Path(str(dst_raw)))
        except PermissionError as exc:
            skipped.append({"record": rec, "error": str(exc)})
            continue

        if not current_path.exists():
            skipped.append({"record": rec, "error": "current_file_missing"})
            continue

        final_restore_path = _unique_destination_path(original_path)
        try:
            final_restore_path = resolve_safe_path(safe_root, final_restore_path)
        except PermissionError as exc:
            skipped.append({"record": rec, "error": str(exc)})
            continue

        entry = {
            "dry_run": dry_run,
            "action": "undo_move",
            "from_current": str(current_path),
            "to_original": str(final_restore_path),
        }

        if dry_run:
            restored.append(entry)
            continue

        final_restore_path.parent.mkdir(parents=True, exist_ok=True)
        shutil.move(str(current_path), str(final_restore_path))
        entry["timestamp"] = datetime.now(timezone.utc).isoformat()
        restored.append(entry)
        undo_log_entries.append(entry)

    if not dry_run and undo_log_entries:
        with safe_journal.open("a", encoding="utf-8") as jf:
            for item in undo_log_entries:
                jf.write(json.dumps(item, ensure_ascii=False) + "\n")

    return {
        "mode": "undo",
        "dry_run": dry_run,
        "restored_count": len(restored),
        "skipped_count": len(skipped),
        "journal": str(safe_journal),
        "items": restored,
        "skipped": skipped,
    }


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="أداة سطر أوامر لتخطيط وتنظيم الملفات والتراجع عنها بأمان."
    )
    parser.add_argument(
        "--dir",
        type=Path,
        required=True,
        help="مسار المجلد الجذري المراد تنظيمه أو التراجع عن تنظيمه.",
    )
    parser.add_argument(
        "--journal",
        type=Path,
        default=None,
        help="مسار ملف سجل العمليات JSONL (الافتراضي: <dir>/.intelli_file_journal.jsonl).",
    )
    parser.add_argument(
        "--no-dedup",
        action="store_true",
        help="تعطيل نقل الملفات المكررة (حسب بصمة SHA-256) إلى مجلد _duplicates.",
    )
    parser.add_argument(
        "--json",
        action="store_true",
        help="طباعة التقرير النهائي بصيغة JSON.",
    )
    parser.add_argument(
        "--undo",
        action="store_true",
        help="إعادة الملفات المنقولة إلى مواقعها الأصلية اعتماداً على ملف السجل JSONL.",
    )

    mode_group = parser.add_mutually_exclusive_group()
    mode_group.add_argument(
        "--dry-run",
        action="store_true",
        help="معاينة الخطة أو التراجع فقط دون نقل أو تعديل أي ملف (الوضع الافتراضي).",
    )
    mode_group.add_argument(
        "--apply",
        action="store_true",
        help="تنفيذ التنظيم أو التراجع فعلياً على الملفات وحفظ السجل.",
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    root_dir = args.dir.resolve()
    journal_path = (
        args.journal.resolve()
        if args.journal is not None
        else (root_dir / ".intelli_file_journal.jsonl")
    )

    # الوضع الافتراضي هو dry_run=True ما لم يُمرَّر --apply صراحة
    dry_run = not args.apply

    try:
        if args.undo:
            result = undo_from_journal(
                root_dir=root_dir,
                journal_path=journal_path,
                dry_run=dry_run,
            )
        else:
            plan: list[PlannedAction] = plan_organization(
                root_dir=root_dir,
                avoid_duplicates=not args.no_dedup,
            )
            result = apply_plan(
                root_dir=root_dir,
                plan=plan,
                journal_path=journal_path,
                dry_run=dry_run,
            )
            result["items"] = [asdict(x) if hasattr(x, "__dataclass_fields__") else x for x in result["items"]]
    except (FileNotFoundError, PermissionError, ValueError, OSError) as exc:
        print(f"[خطأ] {exc}", file=sys.stderr)
        return 1

    if args.json:
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0

    if args.undo:
        mode_label = (
            "معاينة التراجع (Dry-Run - لم يتم نقل أي ملف)"
            if dry_run
            else "تنفيذ التراجع فعلياً (--undo --apply)"
        )
        print(f"الوضع: {mode_label}")
        print(f"المجلد: {root_dir}")
        print(f"عدد الملفات المعادة/المخطط إعادتها: {result['restored_count']}")
        print(f"عدد العمليات المتجاوزة: {result['skipped_count']}")
        print(f"ملف السجل: {result['journal']}")
        for item in result["items"][:20]:
            print(f"  - {Path(item['from_current']).name} -> {item['to_original']}")
        if len(result["items"]) > 20:
            print(f"  ... وهناك {len(result['items']) - 20} عملية إضافية.")
        return 0

    mode_label = (
        "معاينة (Dry-Run - لم يتم تعديل أي ملف)"
        if dry_run
        else "تنفيذ فعلي (--apply)"
    )
    print(f"الوضع: {mode_label}")
    print(f"المجلد: {root_dir}")
    print(f"عدد العمليات المخططة/المنفذة: {result['executed_count']}")
    print(f"عدد العمليات المتجاوزة: {result['skipped_count']}")
    print(f"ملف السجل: {result['journal']}")

    for item in result["items"][:20]:
        print(f"  - [{item['reason']}] {Path(item['src']).name} -> {item['dst']}")
    if len(result["items"]) > 20:
        print(f"  ... وهناك {len(result['items']) - 20} عملية إضافية.")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())