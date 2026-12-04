#!/usr/bin/env python3
"""CLI for algorithm-v1 SortDriver — classify a flat dump folder into sorted/.

dry-run افتراضياً. التنفيذ الحقيقي عبر RuleEngine.execute (SafeMover إلزامي، بلا حذف).

الاستخدام:
  python3 scripts/sort_classify.py --root "/run/media/xorthomson/My Passport" \
      --folder temp                # dry-run
  python3 scripts/sort_classify.py --root "..." --folder temp --execute
"""
from __future__ import annotations

import argparse
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from src.core.sort_driver import (  # noqa: E402
    build_sorted_ruleset, scan_folder_fast,
)
from src.core.rule_engine import RuleEngine  # noqa: E402


def main() -> int:
    ap = argparse.ArgumentParser(description="algorithm-v1 classify a folder into sorted/")
    ap.add_argument("--root", required=True, help="Drive root containing sorted/")
    ap.add_argument("--folder", required=True, help="Source folder (flat dump) to classify")
    ap.add_argument("--source", default="sorted2", help="Source parent name (default sorted2)")
    ap.add_argument("--primary", default="sorted", help="Primary taxonomy folder (default sorted)")
    ap.add_argument("--execute", action="store_true", help="Actually move (default dry-run)")
    ap.add_argument("--undo", default="", help="Undo log path (JSON) for execute")
    args = ap.parse_args()

    root = Path(args.root).expanduser().resolve()
    base = root / args.primary
    folder = root / args.source / args.folder
    if not folder.is_dir():
        print(f"Error: not a dir: {folder}", file=sys.stderr)
        return 2

    files = scan_folder_fast(folder)
    engine = RuleEngine(build_sorted_ruleset())
    plan = engine.dry_run(files, base_dir=str(base))

    by_rule = Counter(p.rule_name for p in plan.planned_actions)
    print(f"Source: {folder}")
    print(f"Base:   {base}")
    print(f"Mode:   {'EXECUTE' if args.execute else 'DRY-RUN'}")
    print(f"Files:  {len(files)}  planned: {len(plan.planned_actions)}  skipped: {len(plan.skipped_files)}")
    print("By rule:")
    for k, v in by_rule.most_common():
        print(f"  {v:6d}  {k}")

    if not args.execute:
        print("\nDRY-RUN only. Nothing moved.")
        return 0

    undo_path = args.undo or str(root / f"sort_undo_{args.folder}.json")
    entries = engine.execute(plan, undo_log_path=undo_path, batch_id=f"sort-{args.folder}")
    ok = sum(1 for e in entries if e.success)
    fail = [e for e in entries if not e.success]
    print(f"\nEXECUTE done. success={ok} failed={len(fail)} undo={undo_path}")
    for e in fail[:20]:
        print(f"  FAIL {e.file_path}: {e.error_message}")
    return 0 if not fail else 1


if __name__ == "__main__":
    raise SystemExit(main())