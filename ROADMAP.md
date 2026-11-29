# ROADMAP — IntelliFile Manager

> خطة الإصدارات القادمة — تُحدَّث مع كل إصدار. الوضع الحالي: v2.2.0-dev.

## v2.2 — قصاصات التدريب + محرر OCR (هذا الإصدار)

- [x] خدمة OCR المركزية `ocr_service` (تستهلك ocr-core v0.5+)
- [x] قصاصات تدريب SQLite (`src/db/snippet_db.py`) + API كامل (CRUD/approve/reject/export)
- [x] محرر مربعات الويب `edit-ocr` (BBoxEditor + SnippetPanel + GlossarySuggest)
- [x] المسارد الطبية: `/api/glossary/suggest` (741 زوجًا مدمجًا + دعم المسرد الكامل عبر env)
- [x] تصدير HuggingFace: JSONL محلي + رفع صريح يتطلب توكنًا صريحًا
- [x] وضع خفيف بلا LLM (`INTELLIFILE_LIGHTWEIGHT=1`)
- [x] Rate limiting على /api/* (بدون تبعيات جديدة)
- [x] أساس المراقبة (PR #38: SQLite + JSONL observability)

## v2.3 — القياس والجودة

- [x] شروط قواعد واعية بالمحتوى (`content_keywords` مقابل `document_text`) + مسارات API للقواعد (dry-run / apply مع موافقة / undo-batch)
- [x] حواجز أمان موحدة (DRY_RUN / حد الدفعات / مسارات محمية) + عقد خطأ موحد عربي مع request_id + `.env.example`
- [x] نقاط نهاية كشف التكرارات (`/api/duplicates/scan` + `preview-deletion` + `export-csv`) — قراءة فقط فوق خط المراجعة والتراجع
- [x] توثيق معماري: `docs/ARCHITECTURE.md` + ADRs 0002–0006 + اعتماد `docs/DELTA_SPEC.md` حاكماً (D-008)
- [ ] harness قياس CER/WER للعربية على عينة `arabic-medical-ocr-corrections`
- [ ] بوابة تغطية اختبارات في CI + badge في README
- [ ] معالجة أخطاء موحدة للمستندات التالفة (تقرير حالة لكل ملف)
- [ ] توثيق دعم Windows/macOS بجانب Linux

## v2.4 — التوزيع والمراقبة

- [ ] حزم: pip (pyproject كامل) + AppImage + تقييم DMG/MSI
- [ ] `/metrics` (prometheus_client) + logging مركزي
- [ ] لوحة ربط heatmap الثقة بنتائج OCR الحية (بعد استقرار القصاصات)

## v2.5 — دفعة الدلتا (DELTA_SPEC — docs/DELTA_SPEC.md)

> الترتيب الملزم والبوابات في المواصفة. D7/D3 محجوبان حتى حسم PR #95.

- [ ] D5 — schema_version + ترحيل إضافي + نسخة ما-قبل-الترحيل (دفعة B1-PR1)
- [ ] D2 — كاش النصوص والبصمات (دفعة B1-PR2، مشروط بمطابقة ملفات #96)
- [ ] D7 — rename + قوالب وجهة + شروط العمر (محجوب: تعارض #95)
- [ ] D3 — شرط content_regex (محجوب: نفس الملف)
- [ ] D1+D8 — اقتراحات AI للوحة التفضيلات + طبقة whitelist
- [ ] D9 — الجسر الموحد organize_folder (قواعد أولاً → AI للباقي)
- [ ] D4 — تكرار صور قريب phash (extra اختياري)
- [ ] D10 — عتبة تحديد مسبق + وضع watcher «اقتراح فقط»
- [ ] D11 — CLI غير تفاعلي حقيقي (scan --dry-run --json)
- [x] D6 — ARCHITECTURE.md + ADRs (منجز 2026-11-30)

## v3 — الرؤية

- [ ] محرك عربي مخصص مدرّب على القصاصات المعتمدة (بعد 5k قصاصة)
- [ ] مزامنة المسرد مع glossary-api
- [ ] واجهة سطح المكتب (PySide6) لمحرر القصاصات بجانب الويب
