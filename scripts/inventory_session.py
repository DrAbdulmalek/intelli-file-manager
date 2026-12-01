#!/usr/bin/env python3
"""CLI: جرد قابل للاستئناف بميزانية زمنية — الأنماط المجرّبة من خط كتب gdrive.

الاستخدام:
    inventory_session.py run ROOT STATE [--budget 120] [--max-files 0] \
        [--hash] [--flush-every 200]
    inventory_session.py status STATE
    inventory_session.py branch-stats STATE
    inventory_session.py reset STATE

رموز الخروج: 0 اكتملت الجولة/الأمر، 2 خطأ استخدام أو حالة تالفة.
"""
import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from src.core.inventory_session import InventorySession  # noqa: E402


def _session_from_state(state: Path, **kw) -> InventorySession:
    try:
        return InventorySession(str(json.loads(state.read_text(encoding="utf-8"))["root"]),
                                str(state), **kw)
    except FileNotFoundError:
        print(f"error: لا يوجد ملف حالة عند {state}", file=sys.stderr)
        sys.exit(2)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    sub = ap.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("run")
    r.add_argument("root"); r.add_argument("state")
    r.add_argument("--budget", type=float, default=0.0)
    r.add_argument("--max-files", type=int, default=0)
    r.add_argument("--hash", action="store_true")
    r.add_argument("--flush-every", type=int, default=200)
    s = sub.add_parser("status"); s.add_argument("state")
    b = sub.add_parser("branch-stats"); b.add_argument("state")
    x = sub.add_parser("reset"); x.add_argument("state")
    a = ap.parse_args(argv)

    if a.cmd == "run":
        sess = InventorySession(a.root, a.state, hash_files=a.hash,
                                flush_every=a.flush_every)
        summary = sess.run(budget_seconds=a.budget, max_files=a.max_files)
        out = summary.to_dict()
        out["overall"] = sess.overall()
        out["pending_estimate"] = sess.pending_estimate()
        print(json.dumps(out, ensure_ascii=False))
        return 0
    if a.cmd == "status":
        print(json.dumps(_session_from_state(Path(a.state)).overall(), ensure_ascii=False))
        return 0
    if a.cmd == "branch-stats":
        print(json.dumps(_session_from_state(Path(a.state)).branch_stats(),
                         ensure_ascii=False, indent=1))
        return 0
    if a.cmd == "reset":
        _session_from_state(Path(a.state)).reset()
        print(json.dumps({"reset": True}, ensure_ascii=False))
        return 0
    return 2


if __name__ == "__main__":
    sys.exit(main())
