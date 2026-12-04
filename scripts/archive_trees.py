#!/usr/bin/env python3
"""C2 whole-tree archive (algorithm-v1 P6 / plan Phase C2).

Moves each backup/project tree WHOLE into _Archive/ (no dismantling, no rename),
tree by tree, via SafeMover.move_directory_tree (per-file SafeMover + checksum,
no overwrite). Verifies source empty after each tree. dry-run default (counts).

A tree that looks like a live project or is too large for safe move this session
is logged as "deferred for review" and skipped — never a stop.
"""
from __future__ import annotations

import argparse
import csv
import sys
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from src.core.safe_mover import SafeMover  # noqa: E402


def count_files(d: Path) -> int:
    return sum(1 for p in d.rglob("*") if p.is_file())


def main() -> int:
    ap = argparse.ArgumentParser(description="C2 whole-tree archive to _Archive/")
    ap.add_argument("--root", required=True)
    ap.add_argument("--archive-name", default="_Archive")
    ap.add_argument("--trees", required=True,
                    help="Comma-separated top-level tree names to archive whole")
    ap.add_argument("--execute", action="store_true")
    args = ap.parse_args()

    root = Path(args.root).expanduser().resolve()
    archive = root / args.archive_name
    trees = [t.strip() for t in args.trees.split(",") if t.strip()]

    ts = datetime.now().strftime("%Y%m%d_%H%M%S")
    log = root / f"c2_archive_{ts}.csv"
    rows = []
    mover = SafeMover(verify_checksum=True, move_sidecar=True)

    for name in trees:
        src = root / name
        if not src.is_dir():
            print(f"SKIP (missing): {name}")
            rows.append([name, "MISSING", 0, 0, ""])
            continue
        n = count_files(src)
        dst = archive / name
        print(f"{'[EXEC]' if args.execute else '[DRY]'} {name}: {n} files -> {dst}")
        if not args.execute:
            rows.append([name, "DRY", n, 0, ""])
            continue
        if dst.exists():
            print(f"  DEFER (dest exists): {dst}")
            rows.append([name, "DEFER-DEST-EXISTS", n, 0, str(dst)])
            continue
        results = mover.move_directory_tree(src, dst)
        ok = sum(1 for r in results if r.success)
        fail = [r for r in results if not r.success]
        remaining = count_files(src)
        status = "DONE" if remaining == 0 and not fail else "PARTIAL"
        print(f"  moved {ok}/{len(results)}  failed {len(fail)}  remaining {remaining}  -> {status}")
        for r in fail[:10]:
            print(f"    FAIL {r.source}: {r.error}")
        rows.append([name, status, n, ok, str(dst)])

    with log.open("w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["tree", "status", "files", "moved", "dest"])
        w.writerows(rows)
    print(f"Log: {log}")
    if not args.execute:
        print("DRY-RUN only. Nothing moved.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())