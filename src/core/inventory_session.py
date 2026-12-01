"""InventorySession — جلسة جرد قابلة للاستئناف بميزانية زمنية وحفظ تدريجي

تنقل الأنماط المجرّبة من خط أنابيب كتب Google Drive (1040 كتاباً / 10.4GB
بحجم إجمالي — أُنجز بجولات مُقدّرة دون أي فقد) إلى جرد الملفات المحلي هنا:

  1. **دفتر إنجاز بالحالة**: كل ملف يُسجل في ملف حالة بعد نجاح معالجته
     (استبدال ذرّي عبر ``.tmp`` + ``os.replace``) — إعادة التشغيل تتخطى
     المنجز تلقائياً: صفر تكرار بعد أي انقطاع.
  2. **جولات بميزانية زمنية**: ``run(budget_seconds=...)`` يعالج حتى تنتهي
     الميزانية ثم يخرج نظيفاً — نفس نمط ``BUDGET=500`` في خط الكتب.
  3. **حفظ تدريجي**: تدفق الحالة إلى القرص كل ``flush_every`` ملفاً —
     الانقطاع القاسي (kill -9) يفقد على الأكثر ``flush_every`` مدخلاً.
  4. **بصمة تغيّر**: بصمة (الحجم، mtime_ns) لكل مسار — الملف المتغيّر
     يُعالَج من جديد وتُحدَّث سجلته.
  5. **ترتيب حتمي**: مفتاح ترتيب طبيعي (أرقام مضمنة تُرقَّم عددياً) —
     نفس الجذر يعطي نفس تسلسل المعالجة في كل الجلسات.
  6. **تقليم أسراب الضجيج**: نفس استثناءات ``FileInventory`` الافتراضية
     (venv/node_modules/__pycache__/.git/...) — لا يُجرَد ما لا يُفهرَس.
  7. **إحصاء الفروع**: عدد وأحجام ملفات كل فرع رئيسي + رسم الامتدادات —
     نفس نمط ``branch_counts.json``.

لا تشمل هذه الوحدة: أي ذكاء اصطناعي، أي تعديل للملفات (قراءة فقط)،
أي ميزات طبية (ممنوعة وفق PRODUCT_IDENTITY.md)، أي تخزين دائم للسجلات
(الدفتر ملف حالة تشغيلي، والتخزين النهائي مسؤولية طبقة db).
"""
from __future__ import annotations

import hashlib
import json
import logging
import os
import re
import time
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, Iterator, List, Optional

logger = logging.getLogger(__name__)

#: إصدار مخطط ملف الحالة — تغييره يُبطل الدفاتر القديمة بأمان
STATE_SCHEMA_VERSION = 1

#: نفس استثناءات FileInventory الافتراضية (اتساق الجرد مع الفهرسة)
DEFAULT_SKIP_DIRS = frozenset(
    {
        "__pycache__", "node_modules", ".git", ".venv", "venv",
        ".ssh", ".config", ".gnupg", ".pki", ".certs",
    }
)

#: حجم مقطوع القراءة لحساب SHA-256
HASH_CHUNK = 1024 * 1024


def natural_key(rel_path: str) -> tuple:
    """مفتاح ترتيب طبيعي: 'branch/ch2/file10.pdf' > 'file9.pdf' عددياً لا لفظياً."""
    return tuple(int(p) if p.isdigit() else p for p in re.split(r"(\d+)", rel_path))


@dataclass
class SessionSummary:
    """ملخص جولة معالجة واحدة من الجلسة"""

    processed: int = 0              # ملفات جديدة أو متغيّرة عولجت هذه الجولة
    skipped_done: int = 0           # ملفات موجودة في الدفتر ببصمة مطابقة (تخطي)
    budget_hit: bool = False        # انتهت الميزانية الزمنية قبل إفراغ الطابور؟
    hash_of_files: int = 0          # كم ملفاً حُسب له sha256
    duration_seconds: float = 0.0
    errors: List[str] = field(default_factory=list)

    def to_dict(self) -> dict:
        return {
            "processed": self.processed,
            "skipped_done": self.skipped_done,
            "budget_hit": self.budget_hit,
            "hash_of_files": self.hash_of_files,
            "duration_seconds": round(self.duration_seconds, 3),
            "errors_count": len(self.errors),
        }


class InventorySession:
    """جرد قابل للاستئناف لمجلد جذر واحد، بدفتر حالة على القرص

    الاستخدام:

        sess = InventorySession("/library", "/library/.inventory_state.json")
        while True:
            s = sess.run(budget_seconds=120)
            if not s.budget_hit:
                break                      # اكتمل الجرد
        print(sess.branch_stats())         # إحصاء الفروع
    """

    def __init__(
        self,
        root: str,
        state_path: str,
        *,
        skip_hidden: bool = True,
        skip_dirs: Optional[List[str]] = None,
        hash_files: bool = False,
        flush_every: int = 200,
    ):
        """
        Args:
            root: الجذر المراد جردَه (لا يُعدَّل — قراءة فقط)
            state_path: مسار ملف دفتر الحالة (JSON)
            skip_hidden: تخطي المسارات المخفية (تبدأ بنقطة)
            skip_dirs: أسماء مجلدات إضافية لتخطيها (الافتراضي: DEFAULT_SKIP_DIRS)
            hash_files: حساب SHA-256 لكل ملف (مكلف — للكشف عن التكرار)
            flush_every: تدفق الحالة إلى القرص كل N ملفاً
        """
        self.root = Path(root).resolve()
        if not self.root.is_dir():
            raise NotADirectoryError(f"الجذر غير موجود أو ليس مجلداً: {root}")
        self.state_path = Path(state_path)
        self.skip_hidden = skip_hidden
        self.skip_dirs = frozenset(skip_dirs or DEFAULT_SKIP_DIRS)
        self.hash_files = hash_files
        self.flush_every = max(1, int(flush_every))
        self._state = self._load_state()

    # ─── الحالة (الدفتر) ─────────────────────────────────────────────────

    def _load_state(self) -> dict:
        if self.state_path.exists():
            try:
                st = json.loads(self.state_path.read_text(encoding="utf-8"))
                if st.get("schema_version") == STATE_SCHEMA_VERSION \
                        and st.get("root") == str(self.root):
                    return st
                logger.warning("دفتر حالة غير متوافق (إصدار/جذر مختلف) — بدء جديد")
            except (json.JSONDecodeError, OSError) as exc:
                logger.warning(f"دفتر حالة تالف ({exc}) — بدء جديد")
        return {
            "schema_version": STATE_SCHEMA_VERSION,
            "root": str(self.root),
            "done": {},          # rel_path -> {"size","mtime_ns","sha256"?}
            "stats": {"processed_files": 0, "total_size_bytes": 0, "errors": []},
        }

    def flush(self) -> None:
        """استبدال ذرّي لملف الحالة — لا يترك ملفاً نصف مكتوب"""
        tmp = self.state_path.with_suffix(self.state_path.suffix + ".tmp")
        tmp.write_text(json.dumps(self._state, ensure_ascii=False, indent=1),
                       encoding="utf-8")
        os.replace(tmp, self.state_path)

    def reset(self) -> None:
        """مسح الدفتر بالكامل (بدون حذف ملف الحالة من القرص حتى أول flush)"""
        self._state = {
            "schema_version": STATE_SCHEMA_VERSION,
            "root": str(self.root),
            "done": {},
            "stats": {"processed_files": 0, "total_size_bytes": 0, "errors": []},
        }
        self.flush()

    # ─── المسح ───────────────────────────────────────────────────────────

    def _iter_candidates(self) -> Iterator[Path]:
        """كل ملف مؤهل بالترتيب الطبيعي الحتمي (مع تقليم الأسراب والمخفي)"""
        for item in sorted(self.root.rglob("*"),
                           key=lambda p: natural_key(str(p.relative_to(self.root)))):
            if item.is_symlink() or not item.is_file():
                continue
            rel_parts = item.relative_to(self.root).parts
            if self.skip_hidden and any(part.startswith(".") for part in rel_parts):
                continue
            if any(part in self.skip_dirs for part in rel_parts):
                continue
            yield item

    def pending_estimate(self) -> int:
        """كم ملفاً مرشحاً لم يُسجل في الدفتر بعد (بدون معالجة — مسح أسماء فقط)"""
        done = self._state["done"]
        return sum(1 for p in self._iter_candidates() if str(p.relative_to(self.root)) not in done)

    def run(self, budget_seconds: float = 0.0, max_files: int = 0) -> SessionSummary:
        """جولة معالجة واحدة — تتوقف نظيفاً عند انتهاء الميزانية/الحد

        Args:
            budget_seconds: أقصى زمن بالثواني (0 = بلا ميزانية — حتى الإفراغ)
            max_files: أقصى عدد ملفات تُعالجها الجولة (0 = بلا حد)

        Returns:
            SessionSummary بإحصاءات الجولة (والحالة مُدفّقة للقرص دائماً)
        """
        start = time.monotonic()
        summary = SessionSummary()
        done: Dict[str, dict] = self._state["done"]
        stats = self._state["stats"]
        since_flush = 0

        for file_path in self._iter_candidates():
            rel = str(file_path.relative_to(self.root))
            try:
                st = file_path.stat()
            except OSError as exc:
                stats["errors"].append(f"{rel}: {exc}")
                continue

            fingerprint = {"size": st.st_size, "mtime_ns": st.st_mtime_ns}
            prev = done.get(rel)
            if prev is not None and prev.get("size") == fingerprint["size"] \
                    and prev.get("mtime_ns") == fingerprint["mtime_ns"]:
                summary.skipped_done += 1
                continue

            record = dict(fingerprint)
            if self.hash_files:
                try:
                    record["sha256"] = self._hash_file(file_path)
                    summary.hash_of_files += 1
                except OSError as exc:
                    stats["errors"].append(f"{rel}: hash failed: {exc}")
                    continue

            if prev is not None:
                # ملف متغيّر: خصم الحجم القديم من الإجمالي قبل الإضافة الجديدة
                stats["total_size_bytes"] -= prev.get("size", 0)
            done[rel] = record
            stats["processed_files"] += 1
            stats["total_size_bytes"] += st.st_size
            summary.processed += 1
            since_flush += 1
            if since_flush >= self.flush_every:
                self.flush()
                since_flush = 0

            if max_files and summary.processed >= max_files:
                break
            if budget_seconds and (time.monotonic() - start) >= budget_seconds:
                summary.budget_hit = True
                break

        if since_flush:
            self.flush()
        stats["errors"] = stats["errors"][-500:]
        summary.duration_seconds = time.monotonic() - start
        return summary

    @staticmethod
    def _hash_file(file_path: Path) -> str:
        h = hashlib.sha256()
        with open(file_path, "rb") as f:
            while chunk := f.read(HASH_CHUNK):
                h.update(chunk)
        return h.hexdigest()

    # ─── التقارير ────────────────────────────────────────────────────────

    def branch_stats(self) -> Dict[str, dict]:
        """عدد الملفات ومجموع الأحجام لكل فرع رئيسي — نمط branch_counts.json"""
        out: Dict[str, dict] = {}
        for rel, rec in self._state["done"].items():
            branch = rel.split("/", 1)[0]
            b = out.setdefault(branch, {"files": 0, "bytes": 0})
            b["files"] += 1
            b["bytes"] += rec.get("size", 0)
        return dict(sorted(out.items(), key=lambda kv: natural_key(kv[0])))

    def ext_histogram(self, top: int = 15) -> List[tuple]:
        """أكثر الامتدادات شيوعاً في الدفتر"""
        exts = Counter(Path(rel).suffix.lstrip(".").lower() or "(none)"
                       for rel in self._state["done"])
        return exts.most_common(top)

    def overall(self) -> dict:
        """ملخص الجلسة الكاملة من الدفتر"""
        stats = self._state["stats"]
        return {
            "done_files": len(self._state["done"]),
            "processed_total": stats["processed_files"],
            "total_size_bytes": stats["total_size_bytes"],
            "errors": stats["errors"][-20:],
            "errors_count": len(stats["errors"]),
        }
