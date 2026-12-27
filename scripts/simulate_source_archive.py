#!/usr/bin/env python3
"""محاكاة افتراضية لوضع أرشفة المصادر ببيانات اصطناعية مولّدة محلياً فقط.

يبني 10 مصادر (CD-0001..CD-0006, HDD-01..HDD-04) فيها تكرار تام عبر
المصادر، ملفات مخفية، روابط رمزية، أسماء عربية ومشوهة الترميز، PII في
الأسماء، حقوق متنوعة، وأنواع ملفات مختلفة. ثم يشغّل ingest→sort→report→export
ويقيس: الزمن، اكتمال الجرد مقابل الحقيقة المولّدة، صفر الكتابة على المصادر،
دقة كشف التكرار، استبعادات الحقوق وPII، idempotent، وسحب الحقوق بعد sort.

الاستخدام: python3 scripts/simulate_source_archive.py [--root DIR] [--keep]
يطبع JSON بالنتائج. لا يلمس أي بيانات حقيقية ولا يرفع شيئاً لأي مكان.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import sys
import tempfile
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from src.core import source_archive as sa  # noqa: E402

RIGHTS = {
    "CD-0001": "public_domain", "CD-0002": "own_work", "CD-0003": "unknown",
    "CD-0004": "copyrighted", "CD-0005": "cc_by", "CD-0006": "unknown",
    "HDD-01": "own_work", "HDD-02": "unknown", "HDD-03": "public_domain",
    "HDD-04": "copyrighted",
}


def blob(tag: str, size: int) -> bytes:
    seed = hashlib.sha256(tag.encode()).digest()
    return (seed * (size // len(seed) + 1))[:size]


def build_sources(root: Path) -> dict:
    """ينشئ المصادر ويرجع الحقيقة المولّدة: مسارات، بصمات، مجموعات تكرار."""
    truth = {"files": {}, "dup_groups": {}, "pii_paths": [], "symlinks": []}
    shared = {f"shared-{i}": blob(f"shared-{i}", 3000 + i * 977) for i in range(6)}

    def put(src: str, rel: str, data: bytes, dup_key: str | None = None):
        p = root / src / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(data)
        truth["files"][f"{src}/{rel}"] = hashlib.sha256(data).hexdigest()
        if dup_key:
            truth["dup_groups"].setdefault(dup_key, []).append(f"{src}/{rel}")

    exts = ["pdf", "jpg", "mp3", "txt", "exe", "docx", "png", "zip"]
    for idx, src in enumerate(RIGHTS):
        for j in range(14):
            ext = exts[(idx + j) % len(exts)]
            put(src, f"مجلد{j % 3}/ملف-{src}-{j}.{ext}", blob(f"{src}-{j}", 800 + j * 613))
        # نسخ من محتوى مشترك (تكرار تام عبر المصادر)
        for k in range(3):
            key = f"shared-{(idx + k) % 6}"
            put(src, f"نسخ/مشترك-{(idx + k) % 6}.pdf", shared[key], dup_key=key)
        put(src, ".hidden-note.txt", blob(f"hidden-{src}", 500))
        put(src, "empty.txt", b"")
        # اسم مشوه الترميز (mojibake كلاسيكي)
        put(src, "ÙƒØªØ§Ø¨-Ù…Ø´ÙˆÙ‡.pdf", blob(f"moji-{src}", 1200))
        # PII في الاسم: رقم هاتف سوري وبريد
        put(src, "اتصال-0933123456.txt", blob(f"pii-{src}", 700))
        truth["pii_paths"].append(f"{src}/اتصال-0933123456.txt")
        # رابط رمزي لملف داخل المصدر وآخر لمجلد
        target = root / src / "مجلد0" / f"ملف-{src}-0.{exts[idx % len(exts)]}"
        link = root / src / "رابط-ملف.lnk"
        if target.exists():
            link.symlink_to(target)
            truth["symlinks"].append(f"{src}/رابط-ملف.lnk")
    # ملف غير قابل للقراءة (صلاحيات 000) في مصدرين — كـ root قد يبقى مقروءاً
    for src in ("CD-0003", "HDD-02"):
        p = root / src / "مقفل.txt"
        p.write_bytes(blob(f"locked-{src}", 900))
        p.chmod(0)
        truth["files"][f"{src}/مقفل.txt"] = hashlib.sha256(blob(f"locked-{src}", 900)).hexdigest()
    return truth


def snapshot(root: Path) -> dict:
    snap = {}
    for p in sorted(root.rglob("*")):
        rel = str(p.relative_to(root))
        st = p.lstat()
        entry = {"mtime_ns": st.st_mtime_ns, "size": st.st_size, "link": p.is_symlink()}
        if p.is_file() and not p.is_symlink():
            try:
                entry["sha256"] = hashlib.sha256(p.read_bytes()).hexdigest()
            except OSError:
                entry["sha256"] = "UNREADABLE"
        snap[rel] = entry
    return snap


def set_rights(ws: Path, mapping: dict) -> None:
    for sid, rights in mapping.items():
        p = ws / "sources" / sid / "source.json"
        data = json.loads(p.read_text(encoding="utf-8"))
        data["rights"] = rights
        p.write_text(json.dumps(data, ensure_ascii=False, indent=2, sort_keys=True),
                     encoding="utf-8")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", default=None)
    ap.add_argument("--keep", action="store_true")
    args = ap.parse_args()
    base = Path(args.root) if args.root else Path(tempfile.mkdtemp(prefix="sa-sim-"))
    sources_root, ws = base / "sources", base / "workspace"
    sources_root.mkdir(parents=True, exist_ok=True)
    results: dict = {"base": str(base), "timings_s": {}}

    truth = build_sources(sources_root)
    before = snapshot(sources_root)

    t0 = time.perf_counter()
    per_source = {}
    for sid in RIGHTS:
        ts = time.perf_counter()
        media = "cd" if sid.startswith("CD") else "hdd"
        sa.ingest_source(sources_root / sid, ws, source_id=sid, media_type=media)
        per_source[sid] = round(time.perf_counter() - ts, 4)
    results["timings_s"]["ingest_total"] = round(time.perf_counter() - t0, 3)
    results["timings_s"]["ingest_per_source"] = per_source
    set_rights(ws, RIGHTS)

    records = sa.load_all_records(ws)
    rec_keys = {f"{r['source_id']}/{r['original_path']}" for r in records}
    truth_keys = set(truth["files"]) | set(truth["symlinks"])
    results["inventory"] = {
        "truth_entries": len(truth_keys), "records": len(records),
        "missing": sorted(truth_keys - rec_keys), "extra": sorted(rec_keys - truth_keys),
        "unreadable": sum(1 for r in records if r["status"] == "unreadable"),
        "symlinks_recorded": sum(1 for r in records if r["kind"].startswith("symlink")),
        "hidden_recorded": sum(1 for r in records if ".hidden" in r["original_path"]),
        "empty_recorded": sum(1 for r in records if r["name"] == "empty.txt"),
    }
    hash_ok = sum(1 for r in records
                  if r["sha256"] and truth["files"].get(f"{r['source_id']}/{r['original_path']}") == r["sha256"])
    results["inventory"]["hash_matches_truth"] = hash_ok

    dups = sa.find_exact_duplicates(ws)
    found = {frozenset(f"{m['source_id']}/{m['original_path']}" for m in g["copies"])
             for g in dups}
    expected = {frozenset(v) for v in truth["dup_groups"].values() if len(v) > 1}
    # empty.txt مكرر تام حقيقي أيضاً (10 نسخ صفرية) — حقيقة إضافية معروفة
    results["duplicates"] = {
        "groups_found": len(dups), "groups_expected_shared": len(expected),
        "shared_groups_exact": len(found & expected),
        "false_positive_groups": len([g for g in found if g not in expected
                                      and not all(p.endswith("empty.txt") for p in g)]),
        "empty_file_group_found": any(all(p.endswith("empty.txt") for p in g) for g in found),
    }

    for stage, fn in (("report", lambda: sa.write_report(ws)),
                      ("sort", lambda: sa.sort_workspace(ws)),
                      ("export", lambda: sa.export_workspace(ws))):
        ts = time.perf_counter()
        out = fn()
        results["timings_s"][stage] = round(time.perf_counter() - ts, 3)
        if stage == "sort":
            results["sort_summary"] = out
        if stage == "export":
            results["export_summary"] = out

    plan = [json.loads(l) for l in (ws / "sort-plan.jsonl").read_text(encoding="utf-8").splitlines() if l.strip()]
    results["sort_checks"] = {
        "plan_rows": len(plan),
        "pii_flagged": sum(1 for e in plan if e.get("review_reason") == "pii_suspect"
                           or "pii" in str(e.get("review_reasons", ""))),
        "pii_truth": len(truth["pii_paths"]),
        "export_allowed_rows": sum(1 for e in plan if e.get("export_allowed")),
        "export_allowed_from_unknown_or_copyrighted": sum(
            1 for e in plan if e.get("export_allowed")
            and RIGHTS[e["source_id"]] in ("unknown", "copyrighted")),
    }
    exported_files = [str(p.relative_to(ws / "exports")) for p in (ws / "exports").rglob("*")
                      if p.is_file() and "/files/" in str(p)]
    results["export_checks"] = {
        "exported_files": len(exported_files),
        "exported_from_forbidden_sources": [f for f in exported_files
                                            if RIGHTS.get(f.split("/")[0]) in ("unknown", "copyrighted")],
        "exported_pii_named": [f for f in exported_files if "0933123456" in f],
    }

    # idempotent: إعادة كاملة ومقارنة الخطة والحزم
    plan_before = (ws / "sort-plan.jsonl").read_bytes()
    exports_before = sorted(exported_files)
    for sid in RIGHTS:
        sa.ingest_source(sources_root / sid, ws, source_id=sid)
    rights_after_reingest = {}
    for sid in RIGHTS:
        data = json.loads((ws / "sources" / sid / "source.json").read_text(encoding="utf-8"))
        rights_after_reingest[sid] = data["rights"]
    results["reingest_rights_preserved"] = rights_after_reingest == RIGHTS
    results["rights_after_reingest"] = rights_after_reingest
    set_rights(ws, RIGHTS)  # استعادة إن مُسحت، لمتابعة بقية القياسات
    sa.sort_workspace(ws)
    sa.export_workspace(ws)
    results["idempotent"] = {
        "plan_identical": (ws / "sort-plan.jsonl").read_bytes() == plan_before,
        "exports_identical": sorted(str(p.relative_to(ws / "exports"))
                                     for p in (ws / "exports").rglob("*")
                                     if p.is_file() and "/files/" in str(p)) == exports_before,
    }

    # سحب حقوق مصدر معتمد بعد sort ثم export
    set_rights(ws, {"CD-0001": "unknown"})
    sa.export_workspace(ws)
    remaining = [str(p.relative_to(ws / "exports")) for p in (ws / "exports").rglob("*")
                 if p.is_file() and "/files/" in str(p)]
    results["rights_revocation"] = {
        "cd0001_files_remaining_after_revoke": [f for f in remaining if f.startswith("CD-0001/")],
    }

    after = snapshot(sources_root)
    results["zero_write_on_sources"] = before == after
    if before != after:
        results["source_diffs"] = [k for k in set(before) | set(after)
                                   if before.get(k) != after.get(k)][:20]

    print(json.dumps(results, ensure_ascii=False, indent=2, default=str))
    if not args.keep and not args.root:
        shutil.rmtree(base, ignore_errors=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
