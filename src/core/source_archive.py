# -*- coding: utf-8 -*-
"""وضع أرشفة المصادر — ingest والتقرير وخطة فرز sort، كلها قراءة فقط على المصدر.

المبدأ الحاكم (وثيقة الخطة docs/SOURCE_ARCHIVE_PLAN.md في PR #129):
  - مجلد المصدر يُقرأ فقط: لا كتابة ولا تعديل ولا إعادة تسمية ولا حذف
    ولا عزل — أي عملية كتابة على مجلد المصدر خلل في العقد.
  - كل الحالة (source.json وسجلات الملفات والتقارير) تعيش في مجلد العمل
    workspace الخارج عن مجلدات المصادر، والفصل بينهما مفروض برمجياً
    (رفض أي مصدر داخل workspace أو يحتويه).
  - إعادة الإدخال على المصدر نفسه لا تضاعف السجلات (idempotent): سجلات
    المصدر تُعاد كتابتها كاملة من المسح الحالي بذرية (tmp + os.replace).
  - الملف غير القابل للقراءة يُعلَّم في السجل والتقرير مع سببه ولا يُسقط
    بصمت، ولا يدخل مجموعات التكرار بوصفه نسخة سليمة.
  - الروابط الرمزية تُسجَّل كروابط مع هدفها ولا تُتبع خارج المصدر، ولا
    تُعدَّ نسخة من الملف الهدف في حساب التكرار.
  - الحقوق الافتراضية rights = "unknown" = منع الرفع؛ بوابة الحقوق
    لاحقاً وتعبئة القيمة قرار المالك.
  - التجزئة فقط هنا: لا يُحفظ أي محتوى ملف في الفهرس أو التقارير، فحص
    PII يقع في مرحلة sort لاحقاً (قبل أي فهرسة أو رفع) عبر
    pii_gate وsensitive_barrier.

ما لا تفعله هذه المرحلة (حدود صريحة):
  - sort منفَّذة كخطة فرز من السجلات داخل workspace فقط (انظر قسمها
    أسفل الوحدة)؛ لا تصنيف محتوى ولا OCR عربي ولا فهرسة بحث بعد —
    مراحل منفصلة ببواباتها في docs/SOURCE_ARCHIVE_DESIGN.md.
  - لا تكرار قريب (embeddings) — التكرار التام عبر SHA-256 فقط، عبر
    DuplicateDetector القائم (use_embeddings=False).
  - لا حذف ولا نقل ولا رفع لأي مكان — القرار للمالك وحده.
"""
from __future__ import annotations

import json
import os
import re
from collections import Counter
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Iterator, List, Optional

from src.core.safe_mover import compute_sha256

# معرف المصدر: يُستخدم اسماً لمجلد ومجلد سجلات، فلا يجوز أن يحتوي فواصل
# مسار أو يبدأ بنقطة (ملف مخفي) أو يخرج عن ASCII الآمن.
SOURCE_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$")

SCHEMA_VERSION = 1


class SourceArchiveError(Exception):
    """خطأ في عقد أرشفة المصادر (مسار غير صالح، تعارض هوية، الخ)."""


@dataclass
class IngestStats:
    """إحصاءات إدخال مصدر واحد."""

    files_total: int = 0          # كل الملفات المنتظمة (بما فيها الفارغ وغير القابل للقراءة)
    files_hashed: int = 0         # ملفات نُجحت بصمتها SHA-256
    files_unreadable: int = 0     # ملفات عُلّمت غير قابلة للقراءة (لا تُسقط)
    empty_files: int = 0          # ملفات صفرية الحجم (بصمتها بصمة المجموعة الفارغة)
    symlinks: int = 0             # روابط رمزية سُجّلت دون تتبع
    special: int = 0              # أنواع خاصة (أنابيب/أجهزة) سُجّلت دون قراءة
    bytes_total: int = 0          # مجموع أحجام الملفات المنتظمة بحسب lstat
    bytes_hashed: int = 0         # مجموع أحجام الملفات التي نُجحت بصمتها
    errors: List[str] = field(default_factory=list)

    def to_dict(self) -> dict:
        return {
            "files_total": self.files_total,
            "files_hashed": self.files_hashed,
            "files_unreadable": self.files_unreadable,
            "empty_files": self.empty_files,
            "symlinks": self.symlinks,
            "special": self.special,
            "bytes_total": self.bytes_total,
            "bytes_hashed": self.bytes_hashed,
            "errors_count": len(self.errors),
        }


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _resolve_checked(source_dir: str | Path, workspace: str | Path) -> tuple[Path, Path]:
    """التحقق من المسارين وفصل المصدر عن مجلد العمل إلزامياً."""
    src = Path(source_dir).resolve()
    ws = Path(workspace).resolve()
    if not src.is_dir():
        raise SourceArchiveError(f"مجلد المصدر غير موجود أو ليس مجلداً: {source_dir}")
    if src == ws or ws in src.parents or src in ws.parents:
        raise SourceArchiveError(
            "مجلد المصدر ومجلد العمل يجب أن يكونا منفصلين تماماً: "
            "لا يجوز أن يحتوي أحدهما الآخر — الحالة تُكتب في workspace "
            "والمصدر يُقرأ فقط"
        )
    return src, ws


def _walk_source(src: Path) -> Iterator[tuple[str, str]]:
    """يمشي شجرة المصدر قراءةً فقط ويُرجع (نوع، مسار نسبي posix).

    الأنواع: file / symlink_dir / symlink_file / special
    المجلدات المخفية والملفات المخفية تدخل الجرد كلها — أرشفة لا تُخفي.
    الروابط الرمزية (مجلدات وملفات) تُسجَّل ولا تُتبع.
    """
    root = str(src)
    for dirpath, dirnames, filenames in os.walk(root, topdown=True, followlinks=False):
        # مجلدات فرعية هي روابط رمزية: سجّلها ولا تنزل فيها
        keep: List[str] = []
        for d in sorted(dirnames):
            full = os.path.join(dirpath, d)
            rel = os.path.relpath(full, root).replace(os.sep, "/")
            if os.path.islink(full):
                yield "symlink_dir", rel
            else:
                keep.append(d)
        dirnames[:] = keep
        for f in sorted(filenames):
            full = os.path.join(dirpath, f)
            rel = os.path.relpath(full, root).replace(os.sep, "/")
            if os.path.islink(full):
                yield "symlink_file", rel
            elif os.path.isfile(full):
                yield "file", rel
            else:
                yield "special", rel


def _category_of(name: str) -> str:
    from src.db.schemas import FileCategory

    ext = name.rsplit(".", 1)[-1].lower() if "." in name else ""
    return FileCategory.from_extension(ext).value


def ingest_source(
    source_dir: str | Path,
    workspace: str | Path,
    *,
    source_id: Optional[str] = None,
    media_type: str = "folder",
) -> dict:
    """إدخال مجلد مصدر واحد إلى workspace — قراءة فقط على المصدر.

    يجرد كل الملفات (بما فيها المخفية والمجلدات الفرعية)، يبصم كل ملف
    قابل للقراءة بـ SHA-256، يوسم كل سجل بمعرف المصدر ومساره الأصلي،
    ويكتب سجل المصدر source.json وسجل الملفات JSONL في مجلد العمل.
    إعادة التشغيل على المصدر نفسه تستبدل سجلاته ولا تضاعفها.

    Returns:
        dict: سجل المصدر المكتوب (source.json).

    Raises:
        SourceArchiveError: مصدر غير موجود، أو معرف غير صالح، أو تعارض
            هوية مع مصدر مختلف، أو تداخل المصدر مع مجلد العمل.
    """
    src, ws = _resolve_checked(source_dir, workspace)
    if source_id is None:
        source_id = src.name
    if not SOURCE_ID_RE.match(source_id):
        raise SourceArchiveError(
            f"معرّف المصدر غير صالح: {source_id!r} — المسموح: حروف وأرقام "
            "ونقاط وشرطات وشرطات سفلية، حتى 64 محرفاً، ولا يبدأ بنقطة أو رقم غير حرف/رقم"
        )

    ws_sources = ws / "sources"
    ws_records = ws / "records"
    ws_reports = ws / "reports"
    for d in (ws_sources, ws_records, ws_reports):
        d.mkdir(parents=True, exist_ok=True)

    src_meta_path = ws_sources / source_id / "source.json"
    records_path = ws_records / f"{source_id}.jsonl"

    # حماية الهوية: نفس المعرف = نفس المصدر (إعادة إدخال)، وإلا تعارض
    previous: dict = {}
    if src_meta_path.exists():
        try:
            previous = json.loads(src_meta_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as e:
            raise SourceArchiveError(
                f"سجل المصدر القائم تالف ولا يمكن قراءته ({src_meta_path}): {e}"
            ) from e
        if previous.get("original_path") != str(src):
            raise SourceArchiveError(
                f"تعارض هوية: المعرف {source_id!r} مسجّل مسبقاً لمصدر آخر "
                f"({previous.get('original_path')}) — اختر معرفاً آخر عبر --id"
            )

    stats = IngestStats()
    records: List[dict] = []
    ext_counter: Counter = Counter()

    for kind, rel in _walk_source(src):
        full = src / rel
        record = {
            "source_id": source_id,
            "original_path": rel,
            "name": Path(rel).name,
            "kind": kind,
            "status": "ok",
            "size_bytes": 0,
            "sha256": None,
            "category": None,
            "symlink_target": None,
            "mtime_iso": None,
            "error": None,
        }
        if kind == "symlink_file" or kind == "symlink_dir":
            stats.symlinks += 1
            try:
                record["symlink_target"] = os.readlink(full)
            except OSError as e:
                record["error"] = f"readlink failed: {e}"
            records.append(record)
            continue
        if kind == "special":
            stats.special += 1
            record["status"] = "special"
            records.append(record)
            continue

        # ملف منتظم
        try:
            st = full.lstat()
            size = st.st_size
            record["size_bytes"] = size
            record["mtime_iso"] = datetime.fromtimestamp(
                st.st_mtime, tz=timezone.utc
            ).strftime("%Y-%m-%dT%H:%M:%SZ")
        except OSError as e:
            stats.files_unreadable += 1
            record["status"] = "unreadable"
            record["error"] = f"lstat failed: {e}"
            stats.errors.append(f"{rel}: lstat: {e}")
            records.append(record)
            continue

        stats.files_total += 1
        stats.bytes_total += size
        record["category"] = _category_of(record["name"])
        ext = record["name"].rsplit(".", 1)[-1].lower() if "." in record["name"] else ""
        ext_counter[ext or "(بلا امتداد)"] += 1
        if size == 0:
            stats.empty_files += 1

        try:
            digest = compute_sha256(full)
        except OSError as e:
            # الملف موجود لكنه غير قابل للقراءة: علامة لا إسقاط
            stats.files_unreadable += 1
            record["status"] = "unreadable"
            record["error"] = f"{type(e).__name__}: {e}"
            stats.errors.append(f"{rel}: {type(e).__name__}")
            records.append(record)
            continue
        record["sha256"] = digest
        stats.files_hashed += 1
        stats.bytes_hashed += size
        records.append(record)

    # ترتيب ثابت حسب المسار الأصلي — إعادة الإدخال تعطي الملف نفسه
    records.sort(key=lambda r: r["original_path"])

    source_record = {
        "schema_version": SCHEMA_VERSION,
        "id": source_id,
        "media_type": media_type,
        # حقول المالك تُحفظ عند إعادة الإدخال ولا تُمسح: محاكاة
        # 2026-12-28 أظهرت أن إعادة ingest كانت تعيد rights إلى
        # unknown وتمسح العنوان والملاحظات وتاريخ التفريغ.
        "title": previous.get("title") or src.name,
        "original_path": str(src),
        "dumped_at": previous.get("dumped_at", ""),
        "status": "ingested",
        "rights": previous.get("rights") or "unknown",
        "notes": previous.get("notes", ""),
        "ingested_at": _utc_now_iso(),
        "ingested_by": "intelli-file-manager source-archive ingest (read-only)",
        "hash_algorithm": "sha256",
        "stats": stats.to_dict(),
        "top_extensions": dict(ext_counter.most_common(15)),
    }

    # كتابة ذرية داخل workspace فقط (المصدر لم يُلمس)
    src_meta_path.parent.mkdir(parents=True, exist_ok=True)
    _atomic_write_text(src_meta_path,
                       json.dumps(source_record, ensure_ascii=False, indent=2, sort_keys=True))
    _atomic_write_lines(records_path, records)
    return source_record


def load_source_records(workspace: str | Path, source_id: str) -> List[dict]:
    """قراءة سجلات ملفات مصدر واحد من workspace."""
    path = Path(workspace).resolve() / "records" / f"{source_id}.jsonl"
    if not path.is_file():
        return []
    out: List[dict] = []
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line:
            out.append(json.loads(line))
    return out


def load_all_records(workspace: str | Path) -> List[dict]:
    """قراءة سجلات كل المصادر المدخلة في workspace."""
    root = Path(workspace).resolve() / "records"
    out: List[dict] = []
    if not root.is_dir():
        return out
    for path in sorted(root.glob("*.jsonl")):
        for line in path.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if line:
                out.append(json.loads(line))
    return out


def find_exact_duplicates(workspace: str | Path) -> List[dict]:
    """التكرار التام عبر المصادر المدخلة كلها — مجموعات بصمة واحدة في أكثر من موضع.

    يعيد قائمة مجموعات مرتبة تنازلياً بالمساحة القابلة للاسترداد نظرياً؛
    كل مجموعة: البصمة، الحجم، النسخ (المصدر والمسار الأصلي)، والمساحة
    القابلة للاسترداد = الحجم × (عدد النسخ − 1). لا قرارات ولا إجراءات —
    العرض فقط، والروابط الرمزية وغير القابل للقراءة لا تدخلها.
    """
    records = load_all_records(workspace)
    by_hash: dict[str, List[dict]] = {}
    for r in records:
        h = r.get("sha256")
        if h and r.get("status") == "ok":
            by_hash.setdefault(h, []).append(r)

    groups: List[dict] = []
    for h, copies in by_hash.items():
        if len(copies) < 2:
            continue
        copies = sorted(copies, key=lambda r: (r["source_id"], r["original_path"]))
        size = copies[0].get("size_bytes") or 0
        groups.append({
            "sha256": h,
            "size_bytes": size,
            "copies": [
                {"source_id": c["source_id"], "original_path": c["original_path"],
                 "name": c["name"]}
                for c in copies
            ],
            "copy_count": len(copies),
            "reclaimable_bytes": size * (len(copies) - 1),
        })
    groups.sort(key=lambda g: (-g["reclaimable_bytes"], g["sha256"]))
    return groups


def build_report(workspace: str | Path) -> dict:
    """تقرير الجودة عبر كل المصادر المدخلة — بيانات فقط بلا إجراءات."""
    ws = Path(workspace).resolve()
    sources: List[dict] = []
    src_root = ws / "sources"
    if src_root.is_dir():
        for path in sorted(src_root.glob("*/source.json")):
            try:
                sources.append(json.loads(path.read_text(encoding="utf-8")))
            except (OSError, json.JSONDecodeError) as e:
                sources.append({"id": path.parent.name, "status": "corrupt_source_json",
                                "error": str(e)})

    duplicates = find_exact_duplicates(ws)
    totals = {
        "sources": len(sources),
        "files_total": sum(s.get("stats", {}).get("files_total", 0) for s in sources),
        "files_hashed": sum(s.get("stats", {}).get("files_hashed", 0) for s in sources),
        "files_unreadable": sum(s.get("stats", {}).get("files_unreadable", 0) for s in sources),
        "symlinks": sum(s.get("stats", {}).get("symlinks", 0) for s in sources),
        "bytes_total": sum(s.get("stats", {}).get("bytes_total", 0) for s in sources),
        "duplicate_groups": len(duplicates),
        "duplicate_copies": sum(g["copy_count"] for g in duplicates),
        "reclaimable_bytes": sum(g["reclaimable_bytes"] for g in duplicates),
    }
    return {
        "generated_at": _utc_now_iso(),
        "workspace": str(ws),
        "mode": "read-only ingest (source-archive)",
        "rights_default": "unknown",
        "sources": sources,
        "duplicates": duplicates,
        "totals": totals,
    }


def _atomic_write_text(path: Path, text: str) -> None:
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(text, encoding="utf-8")
    os.replace(tmp, path)


def _atomic_write_lines(path: Path, rows: List[dict]) -> None:
    tmp = path.with_name(path.name + ".tmp")
    with tmp.open("w", encoding="utf-8") as fh:
        for row in rows:
            fh.write(json.dumps(row, ensure_ascii=False, sort_keys=True) + "\n")
    os.replace(tmp, path)


def write_report(workspace: str | Path) -> tuple[Path, Path]:
    """كتابة تقرير workspace/reports/report.json وreport.md (يُستبدل كل مرة)."""
    ws = Path(workspace).resolve()
    report = build_report(ws)
    reports_dir = ws / "reports"
    reports_dir.mkdir(parents=True, exist_ok=True)
    json_path = reports_dir / "report.json"
    md_path = reports_dir / "report.md"
    _atomic_write_text(json_path,
                       json.dumps(report, ensure_ascii=False, indent=2, sort_keys=True))
    _atomic_write_text(md_path, format_report_md(report))
    return json_path, md_path


def format_report_md(report: dict) -> str:
    """تحويل بيانات التقرير إلى Markdown عربي مقتضب."""
    t = report["totals"]
    lines: List[str] = [
        "# تقرير أرشفة المصادر — قراءة فقط",
        "",
        f"مولَّد: {report['generated_at']} — الوضع: {report['mode']}",
        f"مجلد العمل: `{report['workspace']}` — الحقوق الافتراضية: `{report['rights_default']}` (منع الرفع)",
        "",
        "## الملخص العام",
        "",
        f"- المصادر: **{t['sources']}** — الملفات: **{t['files_total']}** "
        f"(بصمات ناجحة: {t['files_hashed']}، غير قابلة للقراءة: **{t['files_unreadable']}**، "
        f"روابط رمزية: {t['symlinks']})",
        f"- الحجم الكلي: {t['bytes_total']} بايت",
        f"- مجموعات التكرار التام عبر المصادر: **{t['duplicate_groups']}** "
        f"({t['duplicate_copies']} نسخة) — المساحة القابلة للاسترداد نظرياً: "
        f"**{t['reclaimable_bytes']} بايت**",
        "",
        "## المصادر",
        "",
        "| المعرف | الملفات | بصمات | غير قابل للقراءة | روابط | بايت | الحقوق |",
        "|---|---:|---:|---:|---:|---:|---|",
    ]
    for s in report["sources"]:
        st = s.get("stats", {})
        lines.append(
            "| {id} | {ft} | {fh} | {fu} | {sy} | {bt} | {rights} |".format(
                id=s.get("id", "?"), ft=st.get("files_total", 0),
                fh=st.get("files_hashed", 0), fu=st.get("files_unreadable", 0),
                sy=st.get("symlinks", 0), bt=st.get("bytes_total", 0),
                rights=s.get("rights", "unknown"),
            )
        )
    lines += ["", "## مجموعات التكرار التام (عرض فقط — القرار للمالك)", ""]
    if not report["duplicates"]:
        lines.append("لا توجد مجموعات تكرار تام عبر المصادر المدخلة.")
    for i, g in enumerate(report["duplicates"], 1):
        lines.append(
            f"{i}. بصمة `{g['sha256'][:16]}…` — {g['size_bytes']} بايت × {g['copy_count']} نسخ "
            f"— قابل للاسترداد: {g['reclaimable_bytes']} بايت"
        )
        for c in g["copies"]:
            lines.append(f"   - `{c['source_id']}` ← `{c['original_path']}`")
    unreadable = [
        r for r in load_all_records(report["workspace"])
        if r.get("status") == "unreadable"
    ]
    if unreadable:
        lines += ["", "## ملفات غير قابلة للقراءة (معلَّمة لا مسقطة)", ""]
        for r in unreadable:
            lines.append(
                f"- `{r['source_id']}` ← `{r['original_path']}` — {r.get('error') or 'سبب غير معروف'}"
            )
    lines += [
        "",
        "---",
        "هذا التقرير للقراءة فقط: لا حذف ولا نقل ولا عزل ولا رفع — كل "
        "القرارات (دمج مكررات، عزل، حقوق الرفع) قرار المالك وفق الخطة.",
        "",
    ]
    return "\n".join(lines)


# ─── مرحلة sort: خطة فرز موثقة داخل workspace فقط ─────────────────────────
#
# حدود هذه المرحلة (قرار المالك: تطوير sort أولاً، والأمان أولاً):
#   - تصنيف من سجلات ingest وحدها (فئة الامتداد المسجلة) دون قراءة أي
#     محتوى ملف من المصدر؛ تصنيف المحتوى (magika) وOCR والفهرسة مراحل
#     لاحقة منفصلة لأنها تقرأ المحتوى وتحتاج بواباتها الخاصة.
#   - الناتج خطة فرز (sort-plan.jsonl) وتقرير (reports/sort-report.*)
#     داخل workspace فقط: لا حذف ولا نقل ولا عزل ولا نسخ ولا روابط —
#     المسار المقترح proposed_path نصٌّ في الخطة لا إجراء.
#   - بوابة الحقوق: rights != قيمة معتمدة صراحة => export_allowed=False
#     دائماً، ولا تصنيف يغيّر ذلك.
#   - بوابة PII: فحص اسم الملف ومساره النسبي عبر pii_gate.inspect_text
#     (نص وصفي لا محتوى)؛ أي إصابة => review/pii_suspect ولا يدخل
#     الفرز الاعتيادي. أعداد الأنواع فقط تُسجَّل، لا النص المطابق.
#   - التكرار التام: نسخة مرجعية واحدة (الأولى بترتيب المصدر/المسار)
#     وبقية النسخ duplicate_review — عرض للمالك لا عزل.
#   - idempotent: إعادة التشغيل تعيد توليد الخطة والتقرير كاملين
#     بكتابة ذرية، والمفتاح source_id + original_path ثابت.

# قيم الحقوق الوحيدة التي تسمح بالتصدير لاحقاً (بوابة export)؛ أي قيمة
# أخرى — وفي مقدمتها unknown — تعني المنع.
EXPORTABLE_RIGHTS = frozenset({
    "public_domain", "own_work", "cc0", "cc_by", "cc_by_sa",
    "licensed_free", "owner_approved",
})


def _pii_counts_for_path(original_path: str) -> dict:
    """فحص PII على المسار الوصفي فقط؛ يعيد أعداد الأنواع دون النص المطابق."""
    try:
        from src.plugins.pii_gate import inspect_text
    except Exception:
        # بوابة غير متاحة = لا فرز اعتيادي؛ يُعلَّم للمراجعة بدل التمرير
        return {"pii_gate_unavailable": 1}
    decision = inspect_text(original_path)
    return dict(getattr(decision, "counts", {}) or {})


def _load_sources(ws: Path) -> dict:
    """سجلات المصادر من sources/*/source.json بمفتاح المعرف."""
    out: dict = {}
    root = ws / "sources"
    if root.is_dir():
        for path in sorted(root.glob("*/source.json")):
            try:
                data = json.loads(path.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError) as e:
                raise SourceArchiveError(
                    f"سجل مصدر تالف لا يمكن الفرز فوقه ({path}): {e}") from e
            out[data.get("id") or path.parent.name] = data
    return out


def sort_workspace(workspace: str | Path) -> dict:
    """بناء خطة فرز من سجلات ingest — قراءة على المصادر، كتابة في workspace فقط.

    Returns:
        dict: ملخص الخطة (أعداد لكل وجهة/سبب مراجعة) ومسارات المخرجات.

    Raises:
        SourceArchiveError: workspace بلا مصادر مدخلة أو سجل مصدر تالف.
    """
    ws = Path(workspace).resolve()
    sources = _load_sources(ws)
    if not sources:
        raise SourceArchiveError(
            "لا مصادر مدخلة في workspace — شغّل ingest أولاً قبل sort")
    records = load_all_records(ws)

    # النسخة المرجعية لكل بصمة مكررة: الأولى بترتيب (source_id, original_path)
    canonical: dict[str, tuple] = {}
    for r in sorted(records, key=lambda x: (x["source_id"], x["original_path"])):
        h = r.get("sha256")
        if h and r.get("status") == "ok" and h not in canonical:
            canonical[h] = (r["source_id"], r["original_path"])
    dup_hashes = {g["sha256"] for g in find_exact_duplicates(ws)}

    plan: List[dict] = []
    for r in sorted(records, key=lambda x: (x["source_id"], x["original_path"])):
        src_meta = sources.get(r["source_id"], {})
        rights = src_meta.get("rights", "unknown")
        entry = {
            "source_id": r["source_id"],
            "original_path": r["original_path"],
            "name": r.get("name"),
            "kind": r.get("kind"),
            "status": r.get("status"),
            "size_bytes": r.get("size_bytes") or 0,
            "sha256": r.get("sha256"),
            "category": r.get("category"),
            "rights": rights,
            "export_allowed": rights in EXPORTABLE_RIGHTS,
            "destination": None,        # sorted/<فئة> أو review/<سبب>
            "proposed_path": None,      # نص في الخطة فقط — لا إجراء
            "review_reason": None,
            "duplicate_of": None,
            "pii_counts": {},
        }
        if r.get("kind") != "file" or r.get("status") != "ok":
            entry["destination"] = "review"
            entry["review_reason"] = (
                "unreadable" if r.get("status") == "unreadable"
                else "symlink" if str(r.get("kind", "")).startswith("symlink")
                else "special")
        else:
            pii = _pii_counts_for_path(r["original_path"])
            entry["pii_counts"] = pii
            h = r.get("sha256")
            if pii:
                entry["destination"] = "review"
                entry["review_reason"] = "pii_suspect"
            elif h in dup_hashes and canonical.get(h) != (r["source_id"],
                                                          r["original_path"]):
                entry["destination"] = "review"
                entry["review_reason"] = "duplicate_review"
                entry["duplicate_of"] = {
                    "source_id": canonical[h][0],
                    "original_path": canonical[h][1],
                }
            else:
                category = r.get("category") or "أخرى"
                entry["destination"] = f"sorted/{category}"
                entry["proposed_path"] = (
                    f"sorted/{category}/{r['source_id']}/{r['original_path']}")
        plan.append(entry)

    dest_counter: Counter = Counter(e["destination"] for e in plan)
    reason_counter: Counter = Counter(
        e["review_reason"] for e in plan if e["review_reason"])
    summary = {
        "generated_at": _utc_now_iso(),
        "workspace": str(ws),
        "mode": "sort plan only (no move/copy/delete/quarantine)",
        "sources": len(sources),
        "records": len(plan),
        "destinations": dict(sorted(dest_counter.items())),
        "review_reasons": dict(sorted(reason_counter.items())),
        "export_allowed_records": sum(1 for e in plan if e["export_allowed"]),
        "export_blocked_records": sum(1 for e in plan if not e["export_allowed"]),
        "bytes_planned_sorted": sum(
            e["size_bytes"] for e in plan
            if str(e["destination"]).startswith("sorted/")),
        "bytes_review": sum(
            e["size_bytes"] for e in plan if e["destination"] == "review"),
    }

    reports_dir = ws / "reports"
    reports_dir.mkdir(parents=True, exist_ok=True)
    plan_path = ws / "sort-plan.jsonl"
    _atomic_write_lines(plan_path, plan)
    json_path = reports_dir / "sort-report.json"
    md_path = reports_dir / "sort-report.md"
    _atomic_write_text(json_path, json.dumps(
        {**summary, "plan_file": str(plan_path)},
        ensure_ascii=False, indent=2, sort_keys=True))
    _atomic_write_text(md_path, format_sort_report_md(summary))
    return {**summary, "plan_file": str(plan_path),
            "report_json": str(json_path), "report_md": str(md_path)}


def format_sort_report_md(summary: dict) -> str:
    """ملخص خطة الفرز Markdown عربياً — عرض فقط بلا إجراءات."""
    lines = [
        "# تقرير خطة الفرز — sort (خطة فقط، لا تنفيذ على الملفات)",
        "",
        f"مولَّد: {summary['generated_at']} — الوضع: {summary['mode']}",
        f"مجلد العمل: `{summary['workspace']}`",
        "",
        f"- المصادر: **{summary['sources']}** — السجلات: **{summary['records']}**",
        f"- سجلات يسمح تصديرها لاحقاً: {summary['export_allowed_records']} — "
        f"محظورة بالحقوق: **{summary['export_blocked_records']}** "
        "(unknown = منع الرفع، ولا تصنيف يغيّر ذلك)",
        "",
        "## الوجهات المقترحة",
        "",
    ]
    for dest, count in summary["destinations"].items():
        lines.append(f"- `{dest}`: {count}")
    if summary["review_reasons"]:
        lines += ["", "## أسباب المراجعة", ""]
        for reason, count in summary["review_reasons"].items():
            lines.append(f"- `{reason}`: {count}")
    lines += [
        "",
        "---",
        "هذه خطة موثقة في `sort-plan.jsonl` داخل workspace فقط: لا حذف "
        "ولا نقل ولا عزل ولا نسخ ولا رفع — التنفيذ قرار المالك لاحقاً، "
        "وتصنيف المحتوى وOCR والفهرسة مراحل منفصلة لم تُنفَّذ هنا.",
        "",
    ]
    return "\n".join(lines)


# ─── مرحلة export: حزم داخل workspace فقط، بلا أي رفع خارجي ───────────────
#
# حدود هذه المرحلة (عقد workspace المعتمد، القسم 11 من وثيقة التصميم):
#   - المدخل خطة sort (sort-plan.jsonl) حصراً؛ لا export قبل sort.
#   - لا يُصدَّر إلا سجل export_allowed بحقوق معتمدة صراحة، ويُعاد فحص
#     الحقوق من source.json الحالي وقت التصدير لا من الخطة وحدها —
#     سحب الاعتماد بعد sort يوقف التصدير فوراً.
#   - unknown والمحمي وPII suspect والمكرر المراجع وغير السليم تُستبعد
#     كلها وتُوثق أسبابها في تقرير الاستبعاد، لا تُصدَّر ولا تُسقط بصمت.
#   - النسخ داخل workspace/exports فقط، بقراءة من المصدر دون أي كتابة
#     عليه، مع تحقق بصمة النسخة مقابل سجل ingest؛ اختلاف البصمة =
#     استبعاد موثق لا حزمة فاسدة.
#   - لا رفع لأي مكان خارجي إطلاقاً؛ الحزمة جاهزة لرفع يدوي بقرار المالك.
#   - idempotent: إعادة التشغيل تعيد توليد الحزم والتقارير، وتزيل من
#     exports فقط الملفات التي أدارها manifest سابق ولم تعد مؤهلة.


def _export_exclusion(entry: dict, current_rights: str) -> Optional[str]:
    """سبب استبعاد سجل من التصدير أو None إن كان مؤهلاً — بوابات مزدوجة."""
    if current_rights not in EXPORTABLE_RIGHTS:
        return f"rights_not_approved:{current_rights}"
    if not entry.get("export_allowed"):
        return "rights_not_approved_in_plan"
    if entry.get("destination") == "review":
        return f"review:{entry.get('review_reason') or 'unspecified'}"
    if entry.get("pii_counts"):
        return "pii_suspect"
    if _pii_counts_for_path(entry.get("original_path") or ""):
        return "pii_suspect_recheck"
    if entry.get("kind") != "file" or entry.get("status") != "ok":
        return f"not_ok:{entry.get('kind')}/{entry.get('status')}"
    if not entry.get("sha256"):
        return "missing_sha256"
    return None


def _copy_verified(src_file: Path, dest: Path, expected_sha: str) -> bool:
    """نسخ ذري داخل workspace مع تحقق البصمة؛ True إن طابقت النسخة السجل."""
    if dest.is_file() and not dest.is_symlink():
        try:
            if compute_sha256(dest) == expected_sha:
                return True            # idempotent: نسخة سليمة قائمة
        except OSError:
            pass
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = dest.with_name(dest.name + ".tmp")
    with src_file.open("rb") as fin, tmp.open("wb") as fout:
        while True:
            chunk = fin.read(1024 * 1024)
            if not chunk:
                break
            fout.write(chunk)
    if compute_sha256(tmp) != expected_sha:
        tmp.unlink(missing_ok=True)
        return False
    os.replace(tmp, dest)
    return True


def export_workspace(workspace: str | Path) -> dict:
    """بناء حزم تصدير داخل workspace من خطة sort — بلا رفع خارجي إطلاقاً.

    لكل مصدر له ملفات مؤهلة: exports/<SOURCE_ID>/files/... منسوخة
    ومتحققاً من بصماتها، وmetadata.json وDATASET_CARD.md وSHA256SUMS.
    المستبعد كله موثق بأسبابه في reports/export-report.json/.md.

    Raises:
        SourceArchiveError: لا خطة sort أو سجل مصدر تالف.
    """
    ws = Path(workspace).resolve()
    plan_path = ws / "sort-plan.jsonl"
    if not plan_path.is_file():
        raise SourceArchiveError(
            "لا خطة فرز في workspace — شغّل sort أولاً قبل export")
    sources = _load_sources(ws)
    if not sources:
        raise SourceArchiveError(
            "لا مصادر مدخلة في workspace — شغّل ingest ثم sort قبل export")
    plan = [json.loads(line) for line in
            plan_path.read_text(encoding="utf-8").splitlines() if line.strip()]

    exports_root = ws / "exports"
    manifest_path = exports_root / "export-manifest.jsonl"
    previous_managed: set[str] = set()
    if manifest_path.is_file():
        for line in manifest_path.read_text(encoding="utf-8").splitlines():
            if line.strip():
                previous_managed.add(json.loads(line)["export_path"])

    included: List[dict] = []
    excluded: List[dict] = []
    for entry in sorted(plan, key=lambda e: (e["source_id"], e["original_path"])):
        source_id = entry["source_id"]
        src_meta = sources.get(source_id, {})
        current_rights = src_meta.get("rights", "unknown")
        reason = _export_exclusion(entry, current_rights)
        base = {"source_id": source_id,
                "original_path": entry["original_path"],
                "sha256": entry.get("sha256"),
                "size_bytes": entry.get("size_bytes") or 0,
                "category": entry.get("category"),
                "rights": current_rights}
        if reason:
            excluded.append({**base, "exclusion_reason": reason})
            continue
        src_root = Path(src_meta.get("original_path") or "").resolve()
        src_file = (src_root / entry["original_path"]).resolve()
        if src_root not in src_file.parents and src_file != src_root:
            excluded.append({**base, "exclusion_reason": "path_escapes_source"})
            continue
        if not src_file.is_file() or src_file.is_symlink():
            excluded.append({**base, "exclusion_reason": "source_file_missing"})
            continue
        export_rel = f"{source_id}/files/{entry['original_path']}"
        dest = exports_root / export_rel
        try:
            ok = _copy_verified(src_file, dest, entry["sha256"])
        except OSError as e:
            excluded.append({**base,
                             "exclusion_reason": f"copy_failed:{type(e).__name__}"})
            continue
        if not ok:
            excluded.append({**base, "exclusion_reason": "sha256_mismatch"})
            continue
        included.append({**base, "export_path": export_rel,
                         "destination": entry.get("destination")})

    # إزالة ما أدارته الحزمة سابقاً ولم يعد مؤهلاً (سحب حقوق مثلاً) —
    # داخل exports فقط، وملفات المالك اليدوية هناك لا تُلمس.
    current_managed = {e["export_path"] for e in included}
    removed_stale = 0
    for rel in sorted(previous_managed - current_managed):
        stale = (exports_root / rel).resolve()
        if exports_root.resolve() in stale.parents and stale.is_file():
            stale.unlink()
            removed_stale += 1

    # بطاقة وبيانات كل حزمة مصدر
    by_source: dict[str, List[dict]] = {}
    for e in included:
        by_source.setdefault(e["source_id"], []).append(e)
    packages: List[dict] = []
    for source_id in sorted(by_source):
        files = sorted(by_source[source_id], key=lambda e: e["original_path"])
        src_meta = sources.get(source_id, {})
        pkg_dir = exports_root / source_id
        pkg_dir.mkdir(parents=True, exist_ok=True)
        metadata = {
            "schema_version": SCHEMA_VERSION,
            "source_id": source_id,
            "title": src_meta.get("title") or source_id,
            "media_type": src_meta.get("media_type"),
            "rights": src_meta.get("rights", "unknown"),
            "language": "unknown",
            "generated_at": _utc_now_iso(),
            "upload": "none — package built locally only; upload is owner decision",
            "files": [
                {"original_path": f["original_path"],
                 "export_path": f["export_path"],
                 "sha256": f["sha256"],
                 "size_bytes": f["size_bytes"],
                 "category": f["category"]}
                for f in files
            ],
            "files_count": len(files),
            "bytes_total": sum(f["size_bytes"] for f in files),
        }
        _atomic_write_text(pkg_dir / "metadata.json", json.dumps(
            metadata, ensure_ascii=False, indent=2, sort_keys=True))
        sums = "".join(f"{f['sha256']}  files/{f['original_path']}\n"
                       for f in files)
        _atomic_write_text(pkg_dir / "SHA256SUMS", sums)
        _atomic_write_text(pkg_dir / "DATASET_CARD.md",
                           format_dataset_card_md(metadata, excluded))
        packages.append({"source_id": source_id, "files": len(files),
                         "bytes_total": metadata["bytes_total"],
                         "rights": metadata["rights"],
                         "package_dir": str(pkg_dir)})

    exports_root.mkdir(parents=True, exist_ok=True)
    _atomic_write_lines(manifest_path, included)
    reason_counter: Counter = Counter(e["exclusion_reason"] for e in excluded)
    summary = {
        "generated_at": _utc_now_iso(),
        "workspace": str(ws),
        "mode": "export packages inside workspace only (no external upload)",
        "plan_records": len(plan),
        "exported_files": len(included),
        "exported_bytes": sum(e["size_bytes"] for e in included),
        "excluded_files": len(excluded),
        "exclusion_reasons": dict(sorted(reason_counter.items())),
        "packages": packages,
        "removed_stale_managed_files": removed_stale,
    }
    reports_dir = ws / "reports"
    reports_dir.mkdir(parents=True, exist_ok=True)
    json_path = reports_dir / "export-report.json"
    md_path = reports_dir / "export-report.md"
    _atomic_write_text(json_path, json.dumps(
        {**summary, "excluded": excluded},
        ensure_ascii=False, indent=2, sort_keys=True))
    _atomic_write_text(md_path, format_export_report_md(summary, excluded))
    return {**summary, "manifest_file": str(manifest_path),
            "report_json": str(json_path), "report_md": str(md_path)}


def format_dataset_card_md(metadata: dict, excluded: List[dict]) -> str:
    """بطاقة بيانات الحزمة: المصدر والحقوق والتنقية والحدود."""
    own_excluded = [e for e in excluded
                    if e["source_id"] == metadata["source_id"]]
    reasons: Counter = Counter(e["exclusion_reason"] for e in own_excluded)
    lines = [
        f"# بطاقة بيانات — حزمة {metadata['source_id']}",
        "",
        f"- العنوان: {metadata['title']}",
        f"- المصدر: `{metadata['source_id']}` ({metadata['media_type']})",
        f"- الحقوق: `{metadata['rights']}` — معتمدة صراحة من المالك، "
        "وunknown كان سيمنع بناء الحزمة أصلاً",
        f"- الملفات: {metadata['files_count']} — الحجم: "
        f"{metadata['bytes_total']} بايت — اللغة: غير محددة بعد",
        f"- مولَّدة: {metadata['generated_at']} محلياً داخل workspace؛ "
        "**لم تُرفع لأي مكان** — الرفع قرار مالك منفصل",
        "",
        "## التنقية والاستبعاد",
        "",
        "دخل الحزمة فقط ما اجتاز بوابتي الحقوق وPII ولم يكن مكرراً "
        "مراجعاً ولا غير سليم، وتحققت بصمة كل نسخة مقابل سجل ingest.",
    ]
    if reasons:
        lines += ["", "مستبعد من هذا المصدر بأسبابه:", ""]
        for reason, count in sorted(reasons.items()):
            lines.append(f"- `{reason}`: {count}")
    lines += [
        "",
        "## الحدود",
        "",
        "لا تصنيف محتوى ولا OCR ولا فهرسة في هذه الحزمة بعد؛ الفئات من "
        "الامتداد فقط. البيانات الوصفية الكاملة في `metadata.json` "
        "والبصمات في `SHA256SUMS`.",
        "",
    ]
    return "\n".join(lines)


def format_export_report_md(summary: dict, excluded: List[dict]) -> str:
    """تقرير التصدير Markdown عربياً — ما صُدّر وما استُبعد ولماذا."""
    lines = [
        "# تقرير التصدير — export (حزم داخل workspace فقط، بلا رفع)",
        "",
        f"مولَّد: {summary['generated_at']} — الوضع: {summary['mode']}",
        f"مجلد العمل: `{summary['workspace']}`",
        "",
        f"- سجلات الخطة: {summary['plan_records']} — صُدّر: "
        f"**{summary['exported_files']}** ملفاً "
        f"({summary['exported_bytes']} بايت) في "
        f"{len(summary['packages'])} حزمة — استُبعد: "
        f"**{summary['excluded_files']}** بأسباب موثقة",
        "",
        "## الحزم",
        "",
    ]
    if not summary["packages"]:
        lines.append("لا حزم — لا ملف اجتاز بوابتي الحقوق وPII بعد.")
    for p in summary["packages"]:
        lines.append(f"- `{p['source_id']}`: {p['files']} ملفاً، "
                     f"{p['bytes_total']} بايت، حقوق `{p['rights']}`")
    if summary["exclusion_reasons"]:
        lines += ["", "## أسباب الاستبعاد", ""]
        for reason, count in summary["exclusion_reasons"].items():
            lines.append(f"- `{reason}`: {count}")
    lines += [
        "",
        "---",
        "لم يُرفع أي شيء لأي مكان خارجي، ولم يُحذف أو يُنقل أو يُعزل "
        "شيء من المصادر — النسخ داخل workspace فقط، والرفع قرار المالك.",
        "",
    ]
    return "\n".join(lines)
