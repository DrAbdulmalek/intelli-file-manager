#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""organize_downloads.py — إكمال مهمة «Downloads → GitHub» التي انقطعت بنفاد
حصة Gemini CLI على جهازك. يعمل محليًا بلا أي API: Python قياسي فقط.

الفلسفة (نفس نواة intelli-file-manager):
  dry-run افتراضيًا ← خطة مراجَعة ← apply مع سجل JSONL ← undo كامل.
لا يdelete شيئًا أبدًا: المكررات تُنقل إلى مجلد `_duplicates` مع تسجيل
بصمتها ومصدرها، وغير المصنف يذهب إلى `_unsorted`، والمجهول لا يُلمس.

الاستخدام:
  python3 organize_downloads.py             # خطة جافة (لا تغيير)
  python3 organize_downloads.py --apply     # تنفيذ فعلي + سجل
  python3 organize_downloads.py --undo      # تراجع آخر دفعة apply بالكامل
  python3 organize_downloads.py --purge-duplicates  # حذف مجلد المكررات صراحة
"""
import argparse
import hashlib
import json
import re
import shutil
import sys
import time
from pathlib import Path

# ─── المسارات: عدّلها إن اختلفت — القيم من جلستك على جهازك ────────────────────
HOME = Path.home()
DOWNLOADS = HOME / "Downloads"
GITHUB = HOME / "02_Projects" / "GitHub"
STAGING = GITHUB / "_duplicates"       # مكررات مؤكدة — تُراجع ثم تحذف يدويًا
UNSORTED = GITHUB / "_unsorted"        # كود بلا قاعدة واضحة — مراجعة بشرية
RESEARCH = GITHUB / "_research"        # سجلات جلسات AI وقرارات وتقارير
JOURNAL = GITHUB / "_downloads_organizer_journal.jsonl"

# ─── قواعد التصنيف: اسم النمط → مجلد المشروع (الأول المطابق يفوز) ─────────────
# مبنية على أسماء المشاريع الـ22 الظاهرة في جلستك وعلى الملفات المعروفة منها.
RULES = [
    (r"box[_-]?editor|segment_lines|deskew|transcriber|trocr|paddle|label|"
     r"ocr|handwrit|crop|line_\d|synthetic", "arabic-handwriting-ocr-toolkit"),
    (r"winix|wine", "wine-ecosystem-watch"),
    (r"manjaro|pkgbuild|\.PKGBUILD$", "manjaro-doctor"),
    (r"dicom|faris", "Faris-DICOM-Studio"),
    (r"telegram|tg[_-]", "telegram-tools"),
    (r"dict|قاموس|medical[_-]?term|med_name", "dictionaries-csv"),
    (r"intelli|file[_-]?manager", "intelli-file-manager"),
    (r"omni|prescription|وصفة|medical[_-]?suite|gradio", "omni-medical-suite"),
    (r"radiology|dataset[_-]?registry", "radiology-dataset-registry"),
    (r"correction[_-]?package|p0|p1[_-]?protocol", "correction-package"),
    # سجلات وقرارات وتقارير — وثائق لا كود تشغيلي
    (r"session[_-]?handoff|ai[_-]?worklog|worklog|decision|project[_-]?context|"
     r"تقرير|report|\.docx$|\.md$", RESEARCH.name),
    (r"\.patch$|\.diff$|\.bundle$", RESEARCH.name + "/patches"),
]


def sha256_of(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def classify(name: str) -> tuple[str, str]:
    """يعيد (الهدف، السبب). الهدف اسم مشروع أو مجلد فرز."""
    low = name.lower()
    for pattern, target in RULES:
        if re.search(pattern, low):
            reason = f"يطابق القاعدة {pattern[:28]}…"
            return target, reason
    return UNSORTED.name, "بلا قاعدة مطابقة — مراجعة بشرية"


def unique_destination(dst: Path) -> Path:
    """لا يكتب فوق شيئًا أبدًا: يضيف لاحقة _dl1/_dl2 عند التعارض."""
    if not dst.exists():
        return dst
    i = 1
    while True:
        cand = dst.with_name(f"{dst.stem}_dl{i}{dst.suffix}")
        if not cand.exists():
            return cand
        i += 1


DUPLICATE_ARTIFACT = re.compile(r"\(\d+\)|[-_ ]copy|[-_ ]bak\w*|نسخة|مكرر", re.I)


def build_plan() -> list[dict]:
    items = sorted(p for p in DOWNLOADS.iterdir() if p.is_file())

    # 1) بصمات أولًا ثم تجميع المكررات الداخلية باختيار «الأصل الأنظف اسمًا»
    info: dict[Path, str] = {}
    by_hash: dict[str, list[Path]] = {}
    for src in items:
        try:
            info[src] = sha256_of(src) if src.stat().st_size <= 100 * (1 << 20) else ""
        except OSError:
            info[src] = ""
        if info[src]:
            by_hash.setdefault(info[src], []).append(src)

    staged: dict[Path, str] = {}   # مكرر → اسم الأصل الذي بقى
    for group in by_hash.values():
        if len(group) < 2:
            continue
        canonical = next((p for p in group if not DUPLICATE_ARTIFACT.search(p.name)),
                         group[0])
        for p in group:
            if p is not canonical:
                staged[p] = canonical.name

    # 2) بناء الخطة
    entries = []
    for src in items:
        digest = info[src]
        target, reason = classify(src.name)
        dst = GITHUB / target / src.name
        action, note = "move", reason
        if src in staged:
            action = "stage"
            note = f"مكرر تمامًا لـ {staged[src]} — الأصل الأنظف يبقى"
        elif digest and dst.exists() and sha256_of(dst) == digest:
            action = "stage"
            note = f"نسخة مطابقة موجودة أصلًا في {target}/"
        elif dst.exists():
            action = "move_keep_both"
            note = f"نفس الاسم بمحتوى مختلف عن {target}/ — يُنقل باسم بديل _dl1"
        if action == "stage":                    # المكررات لا تلامس المشروع
            dst = STAGING / target / src.name
        elif action == "move_keep_both":
            dst = unique_destination(dst)
        entries.append({
            "src": str(src), "dst": str(dst),
            "action": action, "target": target, "sha256": digest, "note": note,
        })
    return entries


def show_plan(entries: list[dict]) -> None:
    moves = [e for e in entries if e["action"] == "move"]
    both = [e for e in entries if e["action"] == "move_keep_both"]
    stage = [e for e in entries if e["action"] == "stage"]
    print(f"الخطة: {len(moves)} نقلًا، {len(both)} نقلًا باسم بديل، "
          f"{len(stage)} إلى _duplicates، البقية إلى _unsorted\n")
    for e in entries:
        mark = {"move": "→", "move_keep_both": "⇉", "stage": "≡"}.get(e["action"], "?")
        print(f"  {mark} {Path(e['src']).name}\n      {e['note']}\n      {e['dst']}")


def apply(entries: list[dict]) -> None:
    done = 0
    batch_id = time.strftime("%Y%m%d%H%M%S")
    with open(JOURNAL, "a", encoding="utf-8") as journal:
        for e in entries:
            src, dst = Path(e["src"]), Path(e["dst"])
            if not src.exists():
                print(f"  ⚠ تخطى (نُقل سابقًا؟): {src.name}")
                continue
            dst.parent.mkdir(parents=True, exist_ok=True)
            final = unique_destination(dst) if dst.exists() else dst
            shutil.move(str(src), str(final))
            journal.write(json.dumps({
                "batch": batch_id,
                "action": "move", "from": str(src), "to": str(final),
                "sha256": e["sha256"], "staged_duplicate": e["action"] == "stage",
            }, ensure_ascii=False) + "\n")
            done += 1
            print(f"  ✓ {src.name} → {final.relative_to(GITHUB)}")
    print(f"\nنُفّذ {done} نقلًا. السجل: {JOURNAL}")
    print("للتراجع الكامل: python3 organize_downloads.py --undo")


def undo() -> None:
    if not JOURNAL.exists():
        sys.exit("لا سجلًا للتراجع")
    lines = [json.loads(l) for l in JOURNAL.read_text(encoding="utf-8").splitlines() if l.strip()]
    last_batch = lines[-1]["batch"]
    batch = [l for l in lines if l["batch"] == last_batch]
    restored = 0
    for rec in reversed(batch):                    # LIFO: آخر ملف أولًا
        src, dst = Path(rec["to"]), Path(rec["from"])
        if src.exists() and not dst.exists():
            shutil.move(str(src), str(dst))
            restored += 1
            print(f"  ↩ {src.name} → {dst}")
        else:
            print(f"  ⚠ لا يمكن التراجع بأمان عن {src.name} — اتركه كما هو")
    if restored == len(batch):
        JOURNAL.unlink()
        print(f"تراجع كامل عن {restored} ملفًا — السجل فُرّغ")
    else:
        print(f"تراجع جزئي ({restored}/{len(batch)}) — السجل أبقيه للمراجعة")


def purge_duplicates() -> None:
    if not STAGING.exists() or not any(STAGING.iterdir()):
        sys.exit("مجلد المكررات فارغ أو غير موجود")
    print("محتوى _duplicates (احذف يدويًا بعد المراجعة إن وثقت بمصادرها):")
    for p in sorted(STAGING.rglob("*")):
        if p.is_file():
            print(f"  {p.relative_to(STAGING)}")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--apply", action="store_true")
    ap.add_argument("--undo", action="store_true")
    ap.add_argument("--purge-duplicates", action="store_true")
    args = ap.parse_args()

    if args.undo:
        undo(); return
    if args.purge_duplicates:
        purge_duplicates(); return
    if not DOWNLOADS.exists() or not GITHUB.exists():
        sys.exit(f"تحقق من المسارات: {DOWNLOADS} و {GITHUB}")

    entries = build_plan()
    show_plan(entries)
    if args.apply:
        print("\nتنفيذ فعلي:")
        apply(entries)
    else:
        print("\n(dry-run — أعد التشغيل مع --apply للتنفيذ)")


if __name__ == "__main__":
    main()
