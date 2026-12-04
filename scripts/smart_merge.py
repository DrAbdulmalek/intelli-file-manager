#!/usr/bin/env python3
"""CLI wrapper for SmartMerge — دمج ذكي مجلدًا بمجلد، dry-run افتراضيًا.

الاستخدام:
  python3 scripts/smart_merge.py --root "/run/media/xorthomson/My Passport" --folder dictionaries
  python3 scripts/smart_merge.py --root "/run/media/xorthomson/My Passport" --folder dictionaries --execute
  python3 scripts/smart_merge.py --root "/run/media/xorthomson/My Passport" --all
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

# ضمان إمكانية استيراد حزمة src عند التشغيل من جذر المشروع
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from src.core.smart_merge import SmartMerge, MergeOptions  # noqa: E402


def main() -> int:
    ap = argparse.ArgumentParser(description="SmartMerge: merge a source folder into a primary folder safely")
    ap.add_argument("--root", default=".", help="Drive root containing sorted/ and sorted2/")
    ap.add_argument("--folder", help="One top-level folder inside the source, e.g. dictionaries")
    ap.add_argument("--all", action="store_true", help="Merge the entire source folder")
    ap.add_argument("--execute", action="store_true", help="Actually move files (default: dry-run)")
    ap.add_argument("--primary", default="sorted", help="Primary folder name (default: sorted)")
    ap.add_argument("--source", default="sorted2", help="Source folder name (default: sorted2)")
    args = ap.parse_args()

    if not args.folder and not args.all:
        ap.error("choose --folder <name> or --all")
    if args.folder and args.all:
        ap.error("use either --folder or --all, not both")

    opts = MergeOptions(
        root=args.root, folder=args.folder,
        primary_name=args.primary, source_name=args.source,
    )
    try:
        sm = SmartMerge(opts)
    except FileNotFoundError as e:
        print(f"Error: {e}", file=sys.stderr)
        return 2

    sm.run(execute=args.execute)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
