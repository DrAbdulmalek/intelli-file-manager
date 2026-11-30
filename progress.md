# Progress — intelli-file-manager

> سجل تراكمي للجلسات — الأحدث في الأعلى، مدخل لكل جلسة.
> اللقطة الحالية لآخر جلسة تعيش في `session-handoff.md` (تُستبدل، لا تُضاف).

## 2026-11-29 — شروط محتوى واعية + مسارات API للقواعد (F006)

- **ما أُنجز**: تحليل فجوة بين مواصفة خارجية (فرز محتوى بنمط File Juggler) والكود الفعلي →
  الفجوة الحقيقية: محرك القواعد لا يستهلك `document_text` الموجود أصلًا، ولا مسارات API للقواعد.
  المُضاف: `ConditionField.CONTENT_KEYWORDS` (contains/in/exists على النص المستخرَج، تدهور رشيق) +
  حقن `_content_text` في `RuleEngine._record_to_eval_dict` + ثلاث نقاط API:
  `POST /api/rules/dry-run` و`/api/rules/apply` (بموافقة مراجعة + سجل تراجع داخل الصندوق) و
  `/api/rules/undo-batch`. اختبارات: `tests/unit/test_content_aware_rules.py` (15 اختبارًا —
  وحدة + دورة نقل حقيقية عبر SafeMover + تراجع دفعة + ملفات docx/xlsx/txt/pdf حقيقية + API).
- **تحقق**: `python3 -m pytest tests/unit -q` → **797 passed, 1 skipped** (خط أساس 782 — صفر انحدار) ✅
  + `ruff check` على الملفات الأربعة → نظيف ✅ + `./scripts/verify.sh` → البوابة خضراء ✅.
- **تعطّل**: لا شيء. (فشلان أوليان في الاختبار كانت خطأ الاختبار نفسه: الامتداد يُخزَّن بلا نقطة.)
- **الخطوة التالية**: توحيد مستخرجات النص الأربع في وحدة واحدة (جلسة refactor)، ثم F004
  (بوابة منع الاستيراد المباشر لمحركات OCR).

## 2026-10-05 — تبنّي Harness Engineering v2.0

- **ما أُنجز**: إضافة العقد (`AGENTS.md` مخصص لهذا المستودع) + البوابات
  (`init.sh`, `scripts/verify.sh`, `scripts/session-handoff.py`,
  `scripts/test_mem0_memory.py`) + ملفات الحالة (`feature_list.json`,
  `progress.md`, `session-handoff.md`) + الدليل (`docs/HARNESS.md`).
  كل شيء على فرع `feat/harness-engineering` — صفر تعديل على ملفات قائمة.
- **تحقق**: `bash -n init.sh` ✅ + `bash -n scripts/verify.sh` ✅ +
  `python3 -m py_compile scripts/session-handoff.py scripts/test_mem0_memory.py` ✅ +
  فحص أسرار: لا أسرار متتبعة ✅. (بوابات الاختبارات الكاملة تعمل عبر
  `./init.sh` وCI في بيئة كاملة.)
- **تعطّل**: لا شيء.
- **الخطوة التالية**: مراجعة المالك لهذا PR؛ ثم F004 (بوابة منع الاستيراد المباشر).
