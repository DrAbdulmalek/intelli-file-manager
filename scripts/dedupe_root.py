#!/usr/bin/env python3
"""C1 dedupe-first (algorithm-v1 §5 Phase C1) — loose root files vs sorted/.

Dedupe confirmed duplicates (SHA-256) of root-level loose files against the
sorted/ tree (and sorted2_merged). Duplicates → _Merge_Duplicates/main/<relpath>
(relative structure preserved). No deletion. dry-run default.

Reuses compute_sha256 + safe_move_for_rule_engine (SafeMover) — no parallel mover.
"""
from __future__ import annotations

import argparse
import csv
import sys
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from src.core.smart_merge import compute_sha256  # noqa: E402
from src.core.safe_mover import safe_move_for_rule_engine  # noqa: E402


@dataclass
class Decision:
    name: str
    size: int
    sha: str
    action: str   # DUPLICATE | UNIQUE | CONFLICT | ERROR
    twin: str
    dest: str


def build_index(roots: list[Path]) -> dict:
    """(name,size) -> list of (path, sha_lazy). SHA computed on demand."""
    idx: dict = {}
    for r in roots:
        if not r.is_dir():
            continue
        for p in r.rglob("*"):
            if p.is_file():
                try:
                    idx.setdefault((p.name, p.stat().st_size), []).append(p)
                except OSError:
                    continue
    return idx


def decide(fp: Path, idx: dict, dup_root: Path) -> Decision:
    size = fp.stat().st_size
    cands = idx.get((fp.name, size), [])
    if not cands:
        return Decision(fp.name, size, "", "UNIQUE", "", "")
    h = compute_sha256(fp)
    for c in cands:
        hc = compute_sha256(c)
        if h and hc and not h.startswith("ERROR") and h == hc:
            dest = dup_root / fp.name
            return Decision(fp.name, size, h, "DUPLICATE", str(c), str(dest))
    return Decision(fp.name, size, h, "CONFLICT", str(cands[0]), "")


def main() -> int:
    ap = argparse.ArgumentParser(description="C1 dedupe loose root files vs sorted/")
    ap.add_argument("--root", required=True)
    ap.add_argument("--dup-root-name", default="_Merge_Duplicates/main")
    ap.add_argument("--index-roots", default="sorted,sorted2_merged_2026-12-04",
                    help="Comma-separated subtrees to index for twins")
    ap.add_argument("--execute", action="store_true")
    args = ap.parse_args()

    root = Path(args.root).expanduser().resolve()
    dup_root = root / args.dup_root_name
    idx_roots = [root / x.strip() for x in args.index_roots.split(",") if x.strip()]
    idx = build_index(idx_roots)

    loose = [p for p in root.iterdir() if p.is_file()]
    decisions = [decide(p, idx, dup_root) for p in sorted(loose)]

    from collections import Counter
    c = Counter(d.action for d in decisions)
    print(f"Loose files: {len(loose)}  indexed twins from: {[r.name for r in idx_roots]}")
    print(f"DUPLICATE: {c['DUPLICATE']}  UNIQUE: {c['UNIQUE']}  CONFLICT: {c['CONFLICT']}  ERROR: {c['ERROR']}")

    ts = datetime.now().strftime("%Y%m%d_%H%M%S")
    log = root / f"c1_dedupe_{ts}.csv"
    with log.open("w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["name", "size", "sha256", "action", "twin", "destination"])
        for d in decisions:
            w.writerow([d.name, d.size, d.sha, d.action, d.twin, d.dest])
    print(f"Log: {log}")

    if not args.execute:
        print("DRY-RUN only. Nothing moved.")
        return 0

    moved = 0
    fails = []
    for d in decisions:
        if d.action != "DUPLICATE":
            continue
        src = root / d.name
        dst = dup_root / d.name
        dst.parent.mkdir(parents=True, exist_ok=True)
        ok, final, err = safe_move_for_rule_engine(src, dst, overwrite=False)
        if ok:
            moved += 1
        else:
            fails.append((d.name, err))
    print(f"EXECUTE: moved {moved} duplicates to {dup_root}; failed {len(fails)}")
    for n, e in fails[:20]:
        print(f"  FAIL {n}: {e}")
    return 0 if not fails else 1


if __name__ == "__main__":
    raise SystemExit(main())