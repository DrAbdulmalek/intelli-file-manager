# -*- coding: utf-8 -*-
"""وضع أرشفة المصادر — الهيكل الأولي للقراءة فقط (مرحلة ingest والتقرير).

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
  - لا تصنيف محتوى ولا OCR عربي ولا فهرسة بحث (مرحلة sort، مصمَّمة في
    docs/SOURCE_ARCHIVE_DESIGN.md وغير منفَّذة).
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
        "title": src.name,
        "original_path": str(src),
        "dumped_at": "",           # يكمله المالك (تاريخ التفريغ الفعلي)
        "status": "ingested",
        "rights": "unknown",       # افتراضي البوابة: unknown = منع الرفع
        "notes": "",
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
