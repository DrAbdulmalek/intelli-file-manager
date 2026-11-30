"""حواجز الأمان الموحّدة — الجزء 7.3 من خطة الإنتاج

مصدر الحقيقة: متغيرات البيئة، بادئة المشروع INTELLIFILE_ أساسًا
ومستعار IFM_ (من المواصفة الخارجية) كبديل. القراءة تتم وقت الاستدعاء
لا وقت الاستيراد — لسهولة الاختبار والتبديل دون إعادة تشغيل الاستيراد.

الثلاثة المحمية هنا:
  1. dry_run            → apply يعيد العدد المخطط بلا أي تغيير قرص
  2. max_ops_per_batch  → رفض الدفعات الأكبر من الحد (افتراضي 500)
  3. protected_paths    → جذور محمية: لا عمليات داخلها ولا عليها

فلسفة الحماية للمسارات:
  - SELF_PROTECTED_ROOTS: تحمي الجذر نفسه فقط (حذف "/" أو "/home" مرفوض،
    وما تحتها عادي — /home/user/docs مسموح)
  - TREE_PROTECTED_ROOTS: أشجار نظام تُحمى بالكامل (C:\\Windows، /etc، …)
  - INTELLIFILE_PROTECTED_PATHS / IFM_PROTECTED_PATHS: جذور إضافية
    يحددها المستخدم، تُحمى كأشجار (بفاصلة بينها)
"""
from __future__ import annotations

import logging
import os
import re
from dataclasses import dataclass

logger = logging.getLogger(__name__)

# مسار ويندوز مطلق (سواء بفواصل \\ أو /) — يُعامل كمسار مطلق لا نسبي
_WIN_DRIVE_RE = re.compile(r"^[a-z]:/", re.IGNORECASE)

# الجذور التي تُحمى هي نفسها فقط (الحذف/النقل للجذر نفسه مرفوض)
SELF_PROTECTED_ROOTS: tuple[str, ...] = ("/", "/home", "/root")

# أشجار النظام المحمية بالكامل — يعمل الفحص عبر المنصات بمطابقة نصية
TREE_PROTECTED_ROOTS: tuple[str, ...] = (
    "/System",
    "/etc",
    "/usr",
    "/var",
    "/boot",
    "/proc",
    "/sys",
    "/dev",
    "C:\\Windows",
    "C:\\Program Files",
    "C:\\Program Files (x86)",
)


def _env(name: str, default: str = "") -> str:
    """قراءة متغير بيئة ببادئتين: INTELLIFILE_ أولًا ثم IFM_ (مستعار)"""
    value = os.environ.get(f"INTELLIFILE_{name}", "")
    if value:
        return value
    return os.environ.get(f"IFM_{name}", "") or default


def _env_bool(name: str, default: bool) -> bool:
    raw = _env(name).strip().lower()
    if not raw:
        return default
    if raw in ("1", "true", "yes", "on"):
        return True
    if raw in ("0", "false", "no", "off"):
        return False
    logger.warning("قيمة غير مفهومة لـ %s: %r — يُستخدم الافتراضي %s",
                   name, raw, default)
    return default


def _env_int(name: str, default: int) -> int:
    raw = _env(name).strip()
    if not raw:
        return default
    try:
        return int(raw)
    except ValueError:
        logger.warning("قيمة غير رقمية لـ %s: %r — يُستخدم الافتراضي %s",
                       name, raw, default)
        return default


@dataclass(frozen=True)
class SafetySettings:
    """لقطة إعدادات الأمان لاستدعاء واحد (تُقرأ من البيئة وقت الاستدعاء)"""

    dry_run: bool = False
    max_ops_per_batch: int = 500
    protected_paths_extra: tuple[str, ...] = ()


def load_safety_settings() -> SafetySettings:
    """يبني لقطة الإعدادات من البيئة — يستدعيه كل حاجز لضمان الحداثة"""
    return SafetySettings(
        dry_run=_env_bool("DRY_RUN", False),
        max_ops_per_batch=_env_int("MAX_OPS_PER_BATCH", 500),
        protected_paths_extra=tuple(
            p.strip() for p in _env("PROTECTED_PATHS").split(",") if p.strip()
        ),
    )


def _norm(path: str) -> str:
    """توحيد المسار للمقارنة: توسيع ~ + إزالة ../ + فواصل مائلة موحدة"""
    expanded = os.path.expanduser(str(path).strip())
    normalized = os.path.normpath(expanded)
    return normalized.replace("\\", "/").rstrip("/").lower()


def _is_inside(candidate: str, root: str) -> bool:
    """هل المسار داخل الجذر (أو يساويه)؟ — مطابقة نصية عبر المنصات"""
    r = root.replace("\\", "/").rstrip("/").lower()
    if not r:  # الجذر "/" — يحمي كل شيء (اختيار صريح للمستخدم فقط)
        return True
    return candidate == r or candidate.startswith(r + "/")


def is_protected(path_str: str) -> bool:
    """هل المسار محمي؟ فشل التحليل = محمي (fail-safe، لا fail-open)"""
    if not path_str or not str(path_str).strip():
        return True
    try:
        candidate = _norm(path_str)
    except (ValueError, OSError):
        return True
    # مسار نسبي = قاعدة غير معروفة (لا يمكن الحكم على جذره) → اربح بالحذر.
    # طبقة الـ API تمرر مسارات مطلقة فقط (_validate_path) — فالنسبي هنا شذوذ.
    if not (candidate.startswith("/") or _WIN_DRIVE_RE.match(candidate)):
        return True
    settings = load_safety_settings()
    for root in TREE_PROTECTED_ROOTS + settings.protected_paths_extra:
        if _is_inside(candidate, root):
            return True
    for root in SELF_PROTECTED_ROOTS:
        # تطبيع الجذر أيضًا — "/" يُطبَّع إلى نص فارغ ويطابق المرشح ""
        if candidate == _norm(root):
            return True
    return False


def guard_batch_size(n_ops: int, settings: SafetySettings | None = None) -> None:
    """رفض الدفعات الأكبر من الحد المسموح"""
    s = settings or load_safety_settings()
    if n_ops > s.max_ops_per_batch:
        from .exceptions import BatchTooLargeError
        raise BatchTooLargeError(
            detail=f"{n_ops} عملية > الحد {s.max_ops_per_batch}"
        )


def guard_protected_planned(planned_actions) -> None:
    """رفض أي إجراء مخطط لمس أو يلمس مسارًا محميًا (مصدرًا أو وجهةً)"""
    from .exceptions import ProtectedPathError
    for planned in planned_actions:
        if is_protected(planned.file_path):
            raise ProtectedPathError(detail=str(planned.file_path))
        if planned.target_path and is_protected(planned.target_path):
            raise ProtectedPathError(detail=str(planned.target_path))


def protected_hits(planned_actions) -> list[str]:
    """قائمة المسارات المحمية في خطة (للعرض في dry-run — لا يرفض)"""
    hits: list[str] = []
    for planned in planned_actions:
        if is_protected(planned.file_path):
            hits.append(str(planned.file_path))
        elif planned.target_path and is_protected(planned.target_path):
            hits.append(str(planned.target_path))
    return hits
