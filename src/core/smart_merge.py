"""SmartMerge — دمج ذكي لمجلد مصدر داخل مجلد رئيسي، مجلدًا بمجلد.

الهدف:
  دمج محتويات مجلد مصدر (مثل sorted2) داخل مجلد رئيسي (مثل sorted) بأمان:
    - dry-run افتراضيًا: لا ينقل ولا يعدّل ولا يحذف أي شيء.
    - التكرار (نفس SHA-256): نسخة المصدر تُوجَّه إلى _Merge_Duplicates/ للمراجعة، لا تُحذف.
    - التعارض (نفس المسار أو نفس الاسم+الحجم بمحتوى مختلف): يُحتفظ بالنسختين،
      نسخة المصدر تُنقل بلاحقة _sorted2.
    - الفريد: يُنقل إلى المجلد الرئيسي محافظًا على المسار النسبي.
    - لا حذف لأي ملف مطلقًا.

التكامل مع المشروع:
  - استُخدم SafeMover في وضع --execute للنقل الذرّي المتحفَّق (SHA-256 قبل/بعد، منع الكتابة فوق أي موجود).
  - يُنتج سجل CSV (merge_log_*.csv) وتقرير HTML + JSON لكل عملية.

مثال:
    from src.core.smart_merge import SmartMerge, MergeOptions
    sm = SmartMerge(MergeOptions(root="/drive", folder="dictionaries"))
    report = sm.run(execute=False)   # dry-run
    print(report.summary())
"""
from __future__ import annotations

import csv
import hashlib
import json
import logging
from collections import Counter
from dataclasses import dataclass, field, asdict
from datetime import datetime
from pathlib import Path
from typing import Dict, List, Optional, Tuple, Union

logger = logging.getLogger(__name__)

# فئة التكرار التام: بصمة SHA-256 للملف الفارغ (يُستخدم فقط للتوثيق)
_EMPTY_SHA256 = "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855"

# أنواع الإجراءات
ACT_UNIQUE = "MOVE_UNIQUE"
ACT_DUPLICATE = "DUPLICATE_HASH"
ACT_CONFLICT = "CONFLICT_DIFF_HASH"

_VALID_ACTIONS = (ACT_UNIQUE, ACT_DUPLICATE, ACT_CONFLICT)


def compute_sha256(path: Union[str, Path], chunk_size: int = 1024 * 1024) -> str:
    """يحسب SHA-256 لملف. يعيد "" لو غير موجود، و"ERROR:..." عند الفشل."""
    p = Path(path)
    if not p.exists():
        return ""
    h = hashlib.sha256()
    try:
        with p.open("rb") as f:
            while chunk := f.read(chunk_size):
                h.update(chunk)
        return h.hexdigest()
    except OSError as exc:
        return f"ERROR:{exc}"


@dataclass
class MergeOptions:
    """خيارات عملية الدمج."""
    root: Union[str, Path] = "."
    folder: Optional[str] = None          # اسم مجلد واحد داخل المصدر، أو None للكل
    primary_name: str = "sorted"          # المجلد الرئيسي (وجهة الدمج)
    source_name: str = "sorted2"          # المجلد المصدر
    duplicates_dir: str = "_Merge_Duplicates"
    conflict_suffix: str = "_sorted2"     # لاحقة نسخة المصدر عند التعارض

    @property
    def root_path(self) -> Path:
        return Path(self.root).expanduser().resolve()

    @property
    def primary(self) -> Path:
        return self.root_path / self.primary_name

    @property
    def source(self) -> Path:
        return self.root_path / self.source_name

    @property
    def dup_root(self) -> Path:
        return self.root_path / self.duplicates_dir


@dataclass
class MergeAction:
    """إجراء واحد لملف واحد."""
    source: str
    destination: str
    size_bytes: int
    sha256: str
    action: str
    note: str = ""

    def to_row(self) -> list:
        return [self.source, self.destination, self.size_bytes, self.sha256,
                self.action, self.note]


@dataclass
class MergeReport:
    """تقرير كامل لعملية دمج واحدة."""
    scope: str
    dry_run: bool
    started_at: str
    finished_at: str = ""
    files_in_scope: int = 0
    indexed_keys: int = 0
    actions: List[MergeAction] = field(default_factory=list)
    log_path: str = ""
    json_path: str = ""
    html_path: str = ""

    def summary(self) -> Dict[str, int]:
        c = Counter(a.action for a in self.actions)
        return {
            "unique": c.get(ACT_UNIQUE, 0),
            "duplicates": c.get(ACT_DUPLICATE, 0),
            "conflicts": c.get(ACT_CONFLICT, 0),
            "total": len(self.actions),
        }

    def to_dict(self) -> dict:
        return {
            "scope": self.scope,
            "dry_run": self.dry_run,
            "started_at": self.started_at,
            "finished_at": self.finished_at,
            "files_in_scope": self.files_in_scope,
            "indexed_keys": self.indexed_keys,
            "summary": self.summary(),
            "actions": [asdict(a) for a in self.actions],
            "log_path": self.log_path,
            "json_path": self.json_path,
            "html_path": self.html_path,
        }


class SmartMerge:
    """منفّذ الدمج الذكي الآمن."""

    def __init__(self, options: MergeOptions):
        self.opt = options
        if not self.opt.primary.is_dir() or not self.opt.source.is_dir():
            raise FileNotFoundError(
                f"المسارات غير موجودة: {self.opt.primary} أو {self.opt.source}"
            )

    # ── فهرسة المجلد الرئيسي (اسم+حجم، ومسار نسبي) ──────────────────────
    def _index_primary(self) -> Tuple[Dict[Tuple[str, int], List[Path]], Dict[str, Path]]:
        by_name_size: Dict[Tuple[str, int], List[Path]] = {}
        by_relpath: Dict[str, Path] = {}
        for p in self.opt.primary.rglob("*"):
            if not p.is_file():
                continue
            try:
                st = p.stat()
                by_name_size.setdefault((p.name, st.st_size), []).append(p)
                by_relpath[str(p.relative_to(self.opt.primary))] = p
            except OSError:
                continue
        return by_name_size, by_relpath

    def _unique_dest(self, dest: Path) -> Path:
        """يجد وجهة غير موجودة بإضافة لاحقة _sorted2 ثم _2، _3 ..."""
        if not dest.exists():
            return dest
        stem, suffix, parent = dest.stem, dest.suffix, dest.parent
        first = parent / f"{stem}{self.opt.conflict_suffix}{suffix}"
        if not first.exists():
            return first
        i = 2
        while i < 10000:
            cand = parent / f"{stem}{self.opt.conflict_suffix}_{i}{suffix}"
            if not cand.exists():
                return cand
            i += 1
        raise FileExistsError(f"تعذّر إيجاد اسم فريد: {dest}")

    def _scope_files(self) -> Tuple[str, List[Path]]:
        if self.opt.folder:
            scope = self.opt.source / self.opt.folder
            if not scope.is_dir():
                raise FileNotFoundError(f"المجلد غير موجود في المصدر: {scope}")
            label = f"{self.opt.source_name}/{self.opt.folder}"
            return label, [p for p in scope.rglob("*") if p.is_file()]
        label = f"{self.opt.source_name}/ (all)"
        return label, [p for p in self.opt.source.rglob("*") if p.is_file()]

    # ── التصنيف: يحدد نوع الإجراء لكل ملف ──────────────────────────────
    def _classify(self, src: Path, by_name_size, by_relpath) -> MergeAction:
        rel = src.relative_to(self.opt.source)
        dest = self.opt.primary / rel
        try:
            size = src.stat().st_size
        except OSError as exc:
            return MergeAction(str(src), str(dest), -1, f"ERROR:{exc}",
                               ACT_CONFLICT, "stat_failed")

        # 1) نفس المسار النسبي موجود في الرئيسي → duplicate أو conflict
        existing = by_relpath.get(str(rel))
        if existing is not None:
            h_src = compute_sha256(src)
            h_dst = compute_sha256(existing)
            if h_src and h_dst and not h_src.startswith("ERROR") and h_src == h_dst:
                return MergeAction(str(src), str(self.opt.dup_root / rel), size,
                                   h_src, ACT_DUPLICATE, f"twin={existing}")
            new_dest = self._unique_dest(
                self.opt.primary / rel.parent / f"{src.stem}{self.opt.conflict_suffix}{src.suffix}"
            )
            return MergeAction(str(src), str(new_dest), size, h_src, ACT_CONFLICT,
                               f"same_path_diff_hash twin={existing}")

        # 2) نفس الاسم+الحجم في مكان آخر → duplicate أو conflict
        key = (src.name, size)
        candidates = by_name_size.get(key)
        if candidates:
            candidate = candidates[0]
            h_src = compute_sha256(src)
            h_dst = compute_sha256(candidate)
            if h_src and h_dst and not h_src.startswith("ERROR") and h_src == h_dst:
                return MergeAction(str(src), str(self.opt.dup_root / rel), size,
                                   h_src, ACT_DUPLICATE, f"twin_elsewhere={candidate}")
            final_dest = dest if not dest.exists() else self._unique_dest(dest)
            return MergeAction(str(src), str(final_dest), size, h_src, ACT_CONFLICT,
                               f"same_name_diff_hash twin={candidate}")

        # 3) فريد
        return MergeAction(str(src), str(dest), size, "", ACT_UNIQUE, "")

    # ── التنفيذ الفعلي عبر SafeMover ───────────────────────────────────
    def _execute_action(self, act: MergeAction) -> Tuple[bool, str]:
        from .safe_mover import SafeMover, safe_move_for_rule_engine  # noqa: F401
        src, dst = Path(act.source), Path(act.destination)
        dst.parent.mkdir(parents=True, exist_ok=True)
        if dst.exists():
            dst = self._unique_dest(dst)
        ok, final, err = safe_move_for_rule_engine(src, dst, overwrite=False)
        act.destination = final
        return ok, err

    # ── التشغيل الكامل ────────────────────────────────────────────────
    def run(self, execute: bool = False) -> MergeReport:
        dry_run = not execute
        scope_label, files = self._scope_files()
        now = datetime.now()
        report = MergeReport(
            scope=scope_label, dry_run=dry_run,
            started_at=now.strftime("%Y-%m-%d %H:%M:%S"),
            files_in_scope=len(files),
        )
        print(f"Primary: {self.opt.primary}")
        print(f"Source:  {self.opt.source}  Scope: {scope_label}")
        print(f"Mode: {'DRY-RUN - nothing will move' if dry_run else 'EXECUTE'}")
        print(f"Files in scope: {len(files)}")
        print("-" * 60)

        by_name_size, by_relpath = self._index_primary()
        report.indexed_keys = len(by_name_size)
        print(f"Indexed {report.indexed_keys} name+size keys in {self.opt.primary_name}/")

        for src in sorted(files):
            act = self._classify(src, by_name_size, by_relpath)
            report.actions.append(act)
            rel = src.relative_to(self.opt.source)
            if act.action == ACT_DUPLICATE:
                print(f"[{'DRY-DUP' if dry_run else 'DUP'}] {rel} -> _Merge_Duplicates/")
            elif act.action == ACT_CONFLICT:
                print(f"[{'DRY-CONFLICT' if dry_run else 'CONFLICT'}] {rel} -> {act.destination}")
            else:
                print(f"[{'DRY' if dry_run else 'MOVED'}] {rel} -> {act.destination}")

            if execute and act.action in _VALID_ACTIONS:
                ok, err = self._execute_action(act)
                if not ok:
                    logger.error("فشل نقل %s: %s", act.source, err)
                    act.note = (act.note + " | ERROR: " + err).strip(" |")

        report.finished_at = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        self._write_outputs(report, dry_run)
        return report

    # ── المخرجات: CSV + JSON + HTML ───────────────────────────────────
    def _write_outputs(self, report: MergeReport, dry_run: bool) -> None:
        ts = datetime.now().strftime("%Y%m%d_%H%M%S")
        tag = "DRYRUN" if dry_run else "EXEC"
        root = self.opt.root_path
        log_path = root / f"merge_log_{ts}_{tag}.csv"
        with log_path.open("w", newline="", encoding="utf-8") as f:
            w = csv.writer(f)
            w.writerow(["source", "destination", "size_bytes", "sha256", "action", "note"])
            for a in report.actions:
                w.writerow(a.to_row())
        report.log_path = str(log_path)

        json_path = root / f"merge_report_{ts}_{tag}.json"
        json_path.write_text(json.dumps(report.to_dict(), ensure_ascii=False, indent=2),
                             encoding="utf-8")
        report.json_path = str(json_path)

        html_path = root / f"merge_report_{ts}_{tag}.html"
        html_path.write_text(self._render_html(report), encoding="utf-8")
        report.html_path = str(html_path)

        s = report.summary()
        print("\n=== Summary ===")
        print(f"Scope: {report.scope}")
        print(f"Unique to move: {s['unique']}")
        print(f"Duplicates (hash-confirmed): {s['duplicates']}")
        print(f"Conflicts (both kept): {s['conflicts']}")
        print(f"Log:  {report.log_path}")
        print(f"JSON: {report.json_path}")
        print(f"HTML: {report.html_path}")
        if dry_run:
            print("\n✅ DRY-RUN only. Nothing moved.")
        else:
            print("\n✅ Done. Verify counts, then continue folder-by-folder.")

    @staticmethod
    def _render_html(report: MergeReport) -> str:
        s = report.summary()
        rows = "\n".join(
            f"<tr><td>{a.action}</td><td>{a.size_bytes}</td>"
            f"<td>{a.source}</td><td>{a.destination}</td></tr>"
            for a in report.actions
        )
        mode = "DRY-RUN" if report.dry_run else "EXECUTE"
        return (
            "<!doctype html><html><head><meta charset='utf-8'>"
            "<title>SmartMerge Report</title>"
            "<style>body{font-family:sans-serif;margin:2em}"
            "table{border-collapse:collapse}td,th{border:1px solid #ccc;padding:4px}"
            "th{background:#eee}</style></head><body>"
            f"<h1>SmartMerge — {report.scope}</h1>"
            f"<p><b>Mode:</b> {mode} &middot; <b>Files:</b> {report.files_in_scope}</p>"
            f"<ul><li>Unique: {s['unique']}</li>"
            f"<li>Duplicates: {s['duplicates']}</li>"
            f"<li>Conflicts: {s['conflicts']}</li></ul>"
            "<table><tr><th>Action</th><th>Size</th><th>Source</th>"
            f"<th>Destination</th></tr>{rows}</table>"
            f"<p>Started: {report.started_at} &middot; Finished: {report.finished_at}</p>"
            "</body></html>"
        )
