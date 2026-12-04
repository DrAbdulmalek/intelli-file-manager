"""SortDriver — تطبيق algorithm-v1 على sorted/ بإعادة استخدام بنية المشروع.

لا يبني طبقة موازية؛ يعيد استخدام:
  - FileInventory (المسح + بناء FileRecord + SHA-256 + كشف التكرار)
  - RuleEngine    (التصنيف + dry-run/execute عبر SafeMover، بلا حذف)
  - SafeMover     (النقل الذرّي المتحفَّق)

الجديد فعلياً (خوارزمية v1 فقط، غير موجود بالمشروع):
  - normalize()        (P4): فك URL-encoding + قصّ اللاحقة `_` بعد الامتداد.
  - has_partial_suffix()(P4): كشف التنزيل الجزئي من الامتداد لا من الاسم.
  - build_sorted_ruleset() (§4): جدول قواعد يستهدف مخطط تصنيفات sorted/.
  - adapt_records(): يطبّق normalize/partial-tagging على سجلات FileInventory.
"""
from __future__ import annotations

import logging
from pathlib import Path
from typing import List, Optional
from urllib.parse import unquote

from .file_inventory import FileInventory
from .rule_engine import RuleEngine
from .rule_schemas import Action, Condition, Rule, Ruleset

logger = logging.getLogger(__name__)


def normalize(name: str) -> tuple[str, str]:
    """normalize(name) → (normalized_name, real_ext_lower).

    - url_unquote: `%D8%A7...` → عربي
    - قصّ اللاحقة `_` الزائدة بعد الامتداد: `x.mp3_` → `x.mp3`
    - الامتداد الحقيقي بحروف صغيرة
    لا يغيّر الاسم السليم؛ لا إعادة تسمية على القرص.
    """
    name = unquote(name)
    stem, ext = Path(name).stem, Path(name).suffix
    while ext.endswith("_"):
        ext = ext[:-1]
    if not ext and "." in stem:
        stem2, ext2 = Path(stem).stem, Path(stem).suffix
        while ext2.endswith("_"):
            ext2 = ext2[:-1]
        stem, ext = stem2, ext2
    norm = f"{stem}{ext}" if ext else stem
    return norm, ext.lower().lstrip(".")


def has_partial_suffix(name: str) -> bool:
    """True إذا كان الامتداد الأصلي (بعد فك URL) ينتهي بـ `_` (تنزيل جزئي مشتبه).

    algorithm-v1 §4: اللاحقة `_` بعد الامتداد (mp3_/jpg_/png_/mp4_) — لا أي
    شرطة سفلية في الاسم. مثال: `song.mp3_` → True، `my_song.mp3` → False.
    """
    raw = unquote(name)
    ext = Path(raw).suffix
    if not ext and "." in Path(raw).stem:
        ext = Path(Path(raw).stem).suffix
    return ext.endswith("_")


def _rule(name: str, priority: int, conditions: List[Condition],
          target: str, tag: Optional[str] = None) -> Rule:
    actions = [Action(type="move", target=target)]
    if tag:
        actions.append(Action(type="tag", value=tag))
    return Rule(name=name, priority=priority, conditions=conditions,
                actions=actions, description=f"algorithm-v1 §4 → {target}")


def build_sorted_ruleset() -> Ruleset:
    """جدول §4 كـ Ruleset أول-مطابقة-يفوز (الأخصّ أولوية أعلى)."""
    rules: List[Rule] = [
        _rule("partial-download", 1000,
              [Condition(field="has_tag", op="eq", value="suspected-partial")],
              "review", "suspected-partial"),
        _rule("whatsapp-images", 950,
              [Condition(field="file_name", op="contains", value="WA")],
              "images", "whatsapp"),
        _rule("dictionaries", 900,
              [Condition(field="extension", op="in",
                         value=["bgl", "ifo", "mdf", "mtf", "idx", "cdi", "dict"])],
              "dictionaries"),
        _rule("translation", 880,
              [Condition(field="extension", op="in",
                         value=["sdlxliff", "sdlproj", "tmx", "xliff", "mqxlz"])],
              "translation"),
        _rule("ocr-project", 870,
              [Condition(field="extension", op="in",
                         value=["frdat", "aux", "traineddata"])],
              "ocr-project", "generated"),
        _rule("books", 800,
              [Condition(field="extension", op="in",
                         value=["pdf", "epub", "mobi", "chm"])], "books"),
        _rule("web-pages", 760,
              [Condition(field="extension", op="in",
                         value=["htm", "html", "mhtml"])], "web-pages", "web-page"),
        _rule("images", 700,
              [Condition(field="extension", op="in",
                         value=["jpg", "jpeg", "png", "gif", "bmp"])], "images"),
        _rule("audio", 690,
              [Condition(field="extension", op="in",
                         value=["mp3", "m4a", "amr", "wav"])], "audio"),
        _rule("video", 680,
              [Condition(field="extension", op="in",
                         value=["mp4", "mov", "mkv"])], "video"),
        _rule("apps", 600,
              [Condition(field="extension", op="in",
                         value=["exe", "dll", "msi", "apk"])], "apps"),
        _rule("code", 590,
              [Condition(field="extension", op="in",
                         value=["py", "js", "ts", "java", "dpr", "dproj"])], "code"),
        _rule("documents", 500,
              [Condition(field="extension", op="in",
                         value=["docx", "doc", "xlsx", "xls", "pptx", "ppt", "pps",
                                "txt", "rtf", "csv", "log", "xml", "ini"])], "documents"),
        _rule("compressed", 400,
              [Condition(field="extension", op="in",
                         value=["zip", "rar", "7z"])], "compressed"),
        Rule(name="catch-all-review", priority=100,
             conditions=[Condition(field="extension", op="exists", value=True)],
             actions=[Action(type="move", target="review")],
             description="no category → review/ (algorithm-v1 §5.5)"),
    ]
    return Ruleset(name="algorithm-v1 §4 → sorted taxonomy", rules=rules)


def adapt_records(records: list) -> list:
    """طبّق normalize/partial-tagging على سجلات FileInventory (بلا مسح موازٍ).

    يعيد نفس كائنات FileRecord بعد تعديل الامتداد المطبَّع ووسم suspected-partial.
    """
    for r in records:
        norm, ext = normalize(r.metadata.file_name)
        r.metadata.extension = ext
        if has_partial_suffix(r.metadata.file_name) and "suspected-partial" not in r.metadata.tags:
            r.metadata.tags.append("suspected-partial")
    return records


def scan_folder(folder: Path, *, include_content: bool = False) -> list:
    """امشِ مجلداً عبر FileInventory (المسح المعتمد) ثم طبّق adapt_records."""
    inv = FileInventory(include_content=include_content)
    records = inv.scan_directory(str(folder))
    return adapt_records(records)


def scan_folder_fast(folder: Path) -> list:
    """Metadata-only walk (no SHA-256) + adapt_records — for extension-based
    classification where hashing is unnecessary (algorithm P7 cost avoidance).

    Builds FileRecord directly from stat + normalize; is_duplicate stays False
    (classification does not need it; dedupe is a separate hash pass).
    """
    from ..db.schemas import FileRecord, FileMetadata, FileCategory
    import os
    records = []
    for dirpath, dirnames, filenames in os.walk(folder):
        dirnames[:] = [d for d in dirnames if not d.startswith(".")]
        for name in filenames:
            fp = Path(dirpath) / name
            try:
                size = fp.stat().st_size
            except OSError:
                continue
            norm, ext = normalize(name)
            cat = FileCategory.from_extension(ext).value
            tags = ["suspected-partial"] if has_partial_suffix(name) else []
            md = FileMetadata(
                file_name=name, file_path=str(fp), file_size=size,
                extension=ext, category=cat, tags=tags,
            )
            records.append(FileRecord.from_metadata(metadata=md, document_text=""))
    return records