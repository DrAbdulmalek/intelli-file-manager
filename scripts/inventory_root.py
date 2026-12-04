#!/usr/bin/env python3
"""C0 inventory (read-only) — algorithm-v1 Phase C0.

Metadata-only (no SHA-256) to avoid the heavy-hash cost (P7) on a 300k-file root.
Produces CSV + JSON + HTML in the drive root: counts by type/size/date, largest
dirs, and loose-file listing. No writes to the drive except the reports.
"""
from __future__ import annotations

import argparse
import csv
import json
import os
import sys
from collections import Counter
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))


def _walk_metadata(root: Path):
    """Metadata-only walk (no SHA-256) — avoids P7 heavy-hash cost on 300k files."""
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = [d for d in dirnames if not d.startswith(".")]
        for name in filenames:
            fp = Path(dirpath) / name
            try:
                st = fp.stat()
            except OSError:
                continue
            yield fp, st.st_size


def main() -> int:
    ap = argparse.ArgumentParser(description="C0 read-only inventory of drive root")
    ap.add_argument("--root", required=True)
    ap.add_argument("--out", default="", help="Output prefix (default <root>/inventory_<ts>)")
    args = ap.parse_args()

    root = Path(args.root).expanduser().resolve()

    by_ext: Counter = Counter()
    by_top: Counter = Counter()
    size_total = 0
    n = 0
    loose = []
    for fp, size in _walk_metadata(root):
        n += 1
        ext = fp.suffix.lower().lstrip(".") or "(none)"
        by_ext[ext] += 1
        size_total += size
        rel = fp.relative_to(root)
        top = rel.parts[0] if len(rel.parts) > 1 else "(loose)"
        by_top[top] += 1
        if len(rel.parts) == 1:
            loose.append((fp.name, size))

    ts = datetime.now().strftime("%Y%m%d_%H%M%S")
    prefix = args.out or str(root / f"inventory_{ts}")
    # JSON
    data = {
        "root": str(root), "generated_at": datetime.now().isoformat(),
        "total_files": n, "total_size_bytes": size_total,
        "by_extension": dict(by_ext.most_common()),
        "by_top_dir": dict(by_top.most_common()),
        "loose_files": sorted(loose, key=lambda x: -x[1]),
    }
    Path(prefix + ".json").write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    # CSV (by top dir)
    with open(prefix + ".csv", "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["top_dir", "file_count"])
        for k, v in by_top.most_common():
            w.writerow([k, v])
    # HTML
    rows = "".join(f"<tr><td>{k}</td><td>{v}</td></tr>" for k, v in by_top.most_common())
    Path(prefix + ".html").write_text(
        f"<!doctype html><meta charset='utf-8'><title>Inventory</title>"
        f"<h1>Inventory — {root.name}</h1><p>{n} files · {size_total/1e9:.2f} GB</p>"
        f"<table border=1><tr><th>Top dir</th><th>Files</th></tr>{rows}</table>",
        encoding="utf-8")

    print(f"Total files: {n}  size: {size_total/1e9:.2f} GB")
    print("By top dir:")
    for k, v in by_top.most_common():
        print(f"  {v:8d}  {k}")
    print(f"Loose files: {len(loose)}")
    print(f"Reports: {prefix}.csv/.json/.html")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())