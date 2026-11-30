"""تسلسل استثناءات IFM — عقد خطأ موحّد (الجزء 7.2 من خطة الإنتاج)

كل استثناء يحمل:
  - code: معرّف آلي ثابت للـ API (تُقرأ برمجيًا)
  - message_ar: رسالة عربية جاهزة للعرض للمستخدم
  - detail: تفاصيل تقنية اختيارية (تظهر في السجلات والاستجابة)
  - status_code: رمز HTTP المقترح

المعالج العام في src/api/server.py يحوّل أي IFMException إلى JSONResponse
موحّد: {"error", "message", "detail", "request_id"} — بدل 500 traceback.
"""
from __future__ import annotations


class IFMException(Exception):
    """الأساس الموحّد لكل أخطاء IFM القابلة للعرض"""

    code = "ifm_error"
    message_ar = "حدث خطأ غير متوقع"
    status_code = 500

    def __init__(
        self,
        message_ar: str | None = None,
        *,
        detail: str = "",
        code: str | None = None,
    ):
        if message_ar:
            self.message_ar = message_ar
        if code:
            self.code = code
        self.detail = detail
        super().__init__(self.message_ar)


class FileNotFoundErrorIFM(IFMException):
    """ملف غير موجود — بدل traceback لكل مسار مفقود"""

    code = "file_not_found"
    message_ar = "الملف غير موجود"
    status_code = 404


class PermissionDeniedIFM(IFMException):
    """وصول مرفوض — صلاحيات نظام ملفات أو سياسة"""

    code = "permission_denied"
    message_ar = "الوصول مرفوض — تحقق من صلاحيات الملف"
    status_code = 403


class ProtectedPathError(IFMException):
    """مسار داخل منطقة محمية (حواجز الأمان — الجزء 7.3)"""

    code = "protected_path"
    message_ar = "المسار داخل منطقة محمية — العملية مرفوضة لحماية النظام"
    status_code = 403


class BatchTooLargeError(IFMException):
    """حجم دفعة يتجاوز الحد المسموح"""

    code = "batch_too_large"
    message_ar = "حجم الدفعة يتجاوز الحد المسموح — قسّمها إلى دفعات أصغر"
    status_code = 422


class InvalidOperationError(IFMException):
    """عملية غير صالحة في السياق الحالي"""

    code = "invalid_operation"
    message_ar = "العملية غير صالحة"
    status_code = 422


class DeleteNeedsConfirmationError(InvalidOperationError):
    """حذف بلا تأكيد صريح"""

    code = "delete_needs_confirmation"
    message_ar = "الحذف يحتاج تأكيدًا صريحًا (confirm_destructive)"
    status_code = 422


class OllamaUnavailable(IFMException):
    """محرك الذكاء المحلي غير متاح — تدهور رشيق معلن"""

    code = "ollama_unavailable"
    message_ar = "محرك الذكاء المحلي (Ollama) غير متاح — جرّب الوضع الخفيف"
    status_code = 503
