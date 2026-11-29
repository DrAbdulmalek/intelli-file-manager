# Progress — intelli-file-manager

> سجل تراكمي للجلسات — الأحدث في الأعلى، مدخل لكل جلسة.
> اللقطة الحالية لآخر جلسة تعيش في `session-handoff.md` (تُستبدل، لا تُضاف).

## 2026-11-29 (4) — أرشفة المراجعة المستقلة + DELTA_SPEC + D6 (F009)

- **ما أُنجز**: المالك رفع مراجعة مستقلة كاملة (77,801 بايت) — أُرشفت **حرفياً بايت-ببايت**
  في `docs/independent-review-2026-11-30/` (فهرس README + الملف الكامل). الوثيقة تحمل
  ثلاث قيم جوهرية: اكتشاف أن خطط DeepSeek الثلاث تعيد بناء الموجود (~80% منفذ)،
  مواصفة الدلتا D1–D11 للفجوات الحقيقية، وسكربت ترحيل القصاصات المُختبَر.
  المضاف للتطوير: `docs/DELTA_SPEC.md` معتمد حاكماً (D-008: بوابات + نطاقات مجمّدة
  + قوائم رفض ملزمة)، `docs/ARCHITECTURE.md` (Mermaid + مخازن فعلية + تدفق ملزم)،
  ADRs 0002–0006 (local-first/Ollama، SQLite-stdlib، الحاجز أولاً، لا حذف نهائي،
  MIT نظيف الغرفة) بنمط 0001 القائم، روابط في README، ROADMAP v2.5 لدفعات الدلتا.
- **تحقق**: `python3 -m pytest tests/unit -q` → **830 passed, 1 skipped** ✅
  + `ruff check` نظيف ✅ + `./scripts/verify.sh` أخضر ✅ (تغييرات docs فقط —
  البوابات كاملة لأن السجل التراكمي يتطلبها قبل كل التزام).
- **تعطّل**: لا شيء. ملاحظة: ADR الجديدة بدأت من 0002 لأن 0001 محجوز
  (سياسة تضارب الوجهة — قائمة من 2026-11-20).
- **الخطوة التالية**: اعتماد المالك «معتمد B1» في Issue #89 → تنفيذ D5 (B1-PR1)
  ثم D2 (B1-PR2)؛ حسم #95 يفتح D7/D3 (rename + قوالب الوجهة + شروط العمر).

## 2026-11-29 (3) — نقاط نهاية كشف التكرارات (F008)

- **ما أُنجز**: الرابط المشترك الثالث تبيّن أنه محادثة المصدر (الأجزاء 0-6) — فحص التغطية المتبقية:
  الأجزاء 3 و4 مغطاة أصلًا (AIClassifier بتكامل Ollama كامل + ocr_service)، والفجوة الفعلية:
  DuplicateDetector موجود بلا أي نقطة نهاية API وبلا تصدير CSV وبلا اختبارات.
  المُضاف: `POST /api/duplicates/scan` + `POST /api/duplicates/preview-deletion`
  (ruleset مركّب عبر build_duplicate_ruleset → dry_run → الخطة تُنفَّذ عبر /api/rules/apply
  الموجود) + `GET /api/duplicates/export-csv` (utf-8-sig بعمود keep).
- **تحقق**: `python3 -m pytest tests/unit -q` → **830 passed, 1 skipped** (أساس 820 — صفر انحدار) ✅
  + `ruff check` → نظيف ✅ + `./scripts/verify.sh` → أخضر ✅.
- **تعطّل**: لا شيء. (فشل أولي: افتراضات اختبار معكوسة — كسر التعادل الأبجدي في suggested_keep
  يختار الأخير لا الأول عبر max()؛ وNameError لاستيراد محلي نسيته في نقطة preview.)
- **الخطوة التالية**: دمج المالك للـ PRين الثلاثة؛ مرشّح الشريحة القادمة: توحيد مستخرجات النص
  أو كاش التجزئة/النص (9.3) أو جسر "حذف التكرارات المقبولة" بتكامل أعمق مع apply.

## 2026-11-29 (2) — حواجز أمان موحدة + عقد خطأ موحد (F007)

- **ما أُنجز**: تحليل فجوة الأجزاء 7-14 من المواصفة الخارجية مقابل الكود → الموجود أصلًا:
  مراقبة JSONL، CI، تغليف desktop.spec، تدفق المسح كمولّد، تعافي UndoLog من الانقطاع.
  الناقص فعلًا: معالجات استثناء عالمية، حواجز أمان مركزية، .env.example.
  المُضاف: `src/core/exceptions.py` (تسلسل IFMException: code + message_ar + status_code) +
  `src/core/safety_guards.py` (DRY_RUN / MAX_OPS_PER_BATCH / PROTECTED_PATHS بفلسفة
  جذور-ذاتية-فقط مقابل أشجار-نظام، فشل-آمن للمسارات النسبية) + توصيلهما في
  `/api/rules/apply` + `protected_hits` تحذيريًا في dry-run + معالجان عامان في create_app
  (IFMException → JSON عربي، Exception → 500 JSON مع request_id) + `.env.example`.
- **تحقق**: `python3 -m pytest tests/unit -q` → **820 passed, 1 skipped** (أساس 797 — صفر انحدار) ✅
  + `ruff check` → نظيف ✅ + `./scripts/verify.sh` → أخضر ✅.
- **تعطّل**: لا شيء. (4 فشل أولي: فرضيتا اختبار خاطئتان + تطبيع الجذر الذاتي "/" — أُصلحت.)
- **الخطوة التالية**: دمج المالك للـ PRين المتراكمين؛ ثم كاش التجزئة/النص (الجزء 9.3)
  أو توحيد مستخرجات النص — كلاهما جلسات مستقلة.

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
