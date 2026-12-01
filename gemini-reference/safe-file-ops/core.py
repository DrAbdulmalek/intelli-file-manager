# [مستخرج من محادثة Gemini بتاريخ 2026-12-01 — كود مرجعي غير مُختبَر
# راجعه وشغّل اختباراته على عينة صغيرة قبل أي استخدام إنتاجي.

from dataclasses import dataclass, asdict
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import re
import shutil


@dataclass
class PlannedAction:
    action: str          # "move" أو "rename"
    src: str
    dst: str
    reason: str


def resolve_safe_path(root_dir: Path, target_path: Path) -> Path:
    """
    التحقق من أن المسار يقع داخل root_dir بعد حل المسارات والروابط الرمزية (Fail-Closed).
    """
    safe_root = root_dir.resolve()
    resolved_target = target_path.resolve()
    try:
        resolved_target.relative_to(safe_root)
    except ValueError as exc:
        raise PermissionError(
            f"مرفوض: المسار خارج النطاق المسموح ({safe_root}): {resolved_target}"
        ) from exc
    return resolved_target


def sanitize_filename(name: str) -> str:
    """تنظيف اسم الملف من الرموز الخطرة أو المحارف الفارغة."""
    cleaned = re.sub(r'[\\/:*?"<>|\x00-\x1f]', "_", name).strip()
    return cleaned or "unnamed_file"


def sha256_file(path: Path, chunk_size: int = 65536) -> str:
    """حساب بصمة SHA-256 للملف لاكتشاف التكرار بدقة."""
    h = hashlib.sha256()
    with path.open("rb") as f:
        while True:
            chunk = f.read(chunk_size)
            if not chunk:
                break
            h.update(chunk)
    return h.hexdigest()


CATEGORY_RULES: dict[str, set[str]] = {
    "documents": {".pdf", ".doc", ".docx", ".txt", ".md", ".csv", ".xlsx", ".tmx"},
    "images_scans": {".png", ".jpg", ".jpeg", ".tif", ".tiff", ".webp", ".dcm"},
    "code_data": {".py", ".json", ".jsonl", ".yaml", ".yml", ".sql", ".sqlite", ".db"},
    "archives": {".zip", ".tar", ".gz", ".7z", ".rar"},
}


def detect_category(file_path: Path) -> str:
    ext = file_path.suffix.lower()
    for cat, exts in CATEGORY_RULES.items():
        if ext in exts:
            return cat
    return "others"


def plan_organization(
    root_dir: Path,
    rules: dict[str, set[str]] | None = None,
    avoid_duplicates: bool = True,
) -> list[PlannedAction]:
    """
    بناء خطة تنظيم للملفات المباشرة داخل root_dir دون تعديل أي شيء على القرص.
    """
    safe_root = root_dir.resolve()
    if not safe_root.exists() or not safe_root.is_dir():
        raise FileNotFoundError(f"المجلد غير موجود: {safe_root}")

    active_rules = rules or CATEGORY_RULES
    seen_hashes: set[str] = set()
    plan: list[PlannedAction] = []

    for item in sorted(safe_root.iterdir(), key=lambda p: p.name.lower()):
        if not item.is_file() or item.is_symlink():
            continue

        resolve_safe_path(safe_root, item)

        if avoid_duplicates:
            digest = sha256_file(item)
            if digest in seen_hashes:
                dup_dir = safe_root / "_duplicates"
                dst_candidate = dup_dir / sanitize_filename(item.name)
                resolve_safe_path(safe_root, dst_candidate)
                plan.append(
                    PlannedAction(
                        action="move",
                        src=str(item),
                        dst=str(dst_candidate),
                        reason="duplicate_sha256",
                    )
                )
                continue
            seen_hashes.add(digest)

        ext = item.suffix.lower()
        chosen_cat = "others"
        for cat, exts in active_rules.items():
            if ext in exts:
                chosen_cat = cat
                break

        dest_dir = safe_root / chosen_cat
        dest_file = dest_dir / sanitize_filename(item.name)
        resolve_safe_path(safe_root, dest_file)

        if item != dest_file:
            plan.append(
                PlannedAction(
                    action="move",
                    src=str(item),
                    dst=str(dest_file),
                    reason=f"category:{chosen_cat}",
                )
            )

    return plan


def apply_plan(
    root_dir: Path,
    plan: list[PlannedAction],
    journal_path: Path,
    dry_run: bool = True,
) -> dict:
    """
    تنفيذ الخطة مع دعم dry_run وحفظ سجل تراجع JSONL آمن.
    """
    safe_root = root_dir.resolve()
    safe_journal = resolve_safe_path(safe_root, journal_path)

    executed: list[dict] = []
    skipped: list[dict] = []

    for step in plan:
        src_path = resolve_safe_path(safe_root, Path(step.src))
        dst_path = resolve_safe_path(safe_root, Path(step.dst))

        if not src_path.exists():
            skipped.append({"step": asdict(step), "error": "source_missing"})
            continue

        if dst_path.exists():
            # تجنب الكتابة فوق ملف موجود بنفس الاسم
            stem = dst_path.stem
            suffix = dst_path.suffix
            counter = 1
            while dst_path.exists():
                dst_path = dst_path.with_name(f"{stem}_{counter}{suffix}")
                counter += 1
            resolve_safe_path(safe_root, dst_path)

        if dry_run:
            executed.append(
                {
                    "dry_run": True,
                    "action": step.action,
                    "src": str(src_path),
                    "dst": str(dst_path),
                    "reason": step.reason,
                }
            )
            continue

        dst_path.parent.mkdir(parents=True, exist_ok=True)
        shutil.move(str(src_path), str(dst_path))
        executed.append(
            {
                "dry_run": False,
                "timestamp": datetime.now(timezone.utc).isoformat(),
                "action": step.action,
                "src": str(src_path),
                "dst": str(dst_path),
                "reason": step.reason,
            }
        )

    if not dry_run and executed:
        safe_journal.parent.mkdir(parents=True, exist_ok=True)
        with safe_journal.open("a", encoding="utf-8") as jf:
            for rec in executed:
                jf.write(json.dumps(rec, ensure_ascii=False) + "\n")

    return {
        "dry_run": dry_run,
        "executed_count": len(executed),
        "skipped_count": len(skipped),
        "journal": str(safe_journal),
        "items": executed,
    }