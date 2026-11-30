# DELTA_SPEC — مواصفة الدلتا الحاكمة (دلتا فقط، ليست إعادة بناء)

- **الحالة:** معتمدة كمواصفة حاكمة لتطوير هذا المستودع (قرار D-008 في `memory/decisions.md`)
- **المصدر:** المراجعة المستقلة 2026-11-30 — [docs/independent-review-2026-11-30/](independent-review-2026-11-30/README.md) (أقسام DELTA_SPEC وDELTA_SPEC v2 فيها)
- **بروتوكول التنفيذ:** كل بند = Draft PR مستقل + تعليق Claim في Issue #89 قبل البدء + CI أخضر على SHA الرأس الدقيق

> لكل وكيل (بشر أو آلي): أي بناء لمكوّن مذكور في خانة «الموجود» = رفض تلقائي للمراجعة.
> قيمة المواصفة أنها تحوّل خطط خارجية طموحة إلى **فجوات مضبوطة فوق الأساس القائم**.

## البوابات الحاكمة (غير قابلة للتفاوض)

1. البنية الفعلية: `src/core`, `src/api`, `src/desktop`, `web/` — يُمنع إنشاء `backend/app` أو `frontend/app`.
2. لا مخازن جديدة تكرر UndoLog / ActionLog / PreferenceStore / rule_schemas.
3. لا حذف نهائي (سياسة ADR-0005): send2trash أو وسم أو عزل عبر SafeMover فقط.
4. الحاجز أولاً (ADR-0004): أي قراءة محتوى (نص/EXIF/صورة/تجزئة) تسبقها `is_sensitive_path` — نمط `test_reader_read_prevention.py` القائم.
5. لا تعديل CI القائم (fail-closed، مصفوفة 3.10/3.11، ruff حاجز). لا SQLAlchemy ولا Alembic — SQLite stdlib هو النمط (ADR-0003).
6. الترخيص MIT (ADR-0006): يُمنع نسخ كود GPL (DropIt وغيره). محاكاة أنماط نظيفة الغرفة فقط، مع توثيق المصدر في PR.
7. كل بند = Draft PR مستقل + اختبارات + CI أخضر + تعليق Claim في Issue #89 قبل البدء.
8. كل عملية ملفات تمر عبر: dry-run → مراجعة → SafeMover → UndoLog/ActionLog. لا استثناء.

## النطاقات المجمّدة (حالة الدمج وقت اعتماد المواصفة)

- `src/core/rule_schemas.py` + `rule_engine.py` → **BLOCKED — CONFLICT REVIEW مع PR #95** (يضيف `checksum_before` لنفس الملف). **D7/D3 مؤجلان حتى حسم #95**.
- `src/core/rag_engine.py` + `src/api/server.py` → PR #97 (مفتوح، فحوص 4/4، رأس `e282c0f`).
- feedback / preference / mcp / alphacode → PR #94 (مسودة).
- harness / verify / الوضع الخفيف → PR #96 (تُطابق قائمة ملفاته قبل أي وصل).
- `archive_sort_alphacode/*` + `scripts/archive_sort.py` → PR #95.
- سلسلة الدلتا المطبقة محلياً: `#98` (قواعد المحتوى) ← `#99` (حواجز + عقد خطأ) ← `#100` (API التكرارات) — تُدمج بالترتيب.

## البنود

### D5 — schema_version + ترحيل إضافي + نسخة ما-قبل-الترحيل *(الأولوية 1 — دفعة B1)*
- **الموجود:** `medical_db.py` و`src/db/snippet_db.py` (SQLite stdlib)، `_backup_file` بسقف 100MB/TTL 7d.
- **الفجوة:** لا رقم إصدار مخطط ولا ترحيل موحد؛ لا نسخة DB قبل execute.
- **التنفيذ:** `PRAGMA user_version` + دالة `migrate(db, target)` إضافية فقط (ALTER ADD COLUMN / CREATE IF NOT EXISTS)، نسخة `VACUUM INTO` قبل الترحيل وقبل كل `RuleEngine.execute`، idempotent (لا كتابة إذا محدّث).
- **الملفات:** نمط موحد في `medical_db.py` + `snippet_db.py` + `rule_engine.py` (وصل النسخة).
- **القبول:** قاعدة قديمة تفتح وتُرحَّل بلا فقد صفوف؛ تشغيلان متتاليان بلا أثر ثانٍ؛ نسخة ما-قبل-الدفعة موجودة؛ فشل `integrity_check` → توقف fail-closed.

### D2 — كاش النصوص والبصمات *(الأولوية 2 — دفعة B1، مشروط بمطابقة ملفات #96)*
- **الموجود:** `file_inventory.py` (SHA-256 لكل ملف)، `ocr_service.py`، مستخرجات النصوص.
- **الفجوة:** إعادة تجزئة/استخراج/OCR لنفس الملف غير المتغير في كل مسح.
- **التنفيذ:** `src/core/content_cache.py` (جديد مبرر — لا مكافئ موجود) بنمط SQLite stdlib: مفتاح البصمة `(path, mtime_ns, size)`؛ مفتاح النص `(sha256, extractor, version)`. الـlookup بعد الحاجز دائماً. الملفات الحساسة لا تُخزَّن نصاً إطلاقاً. تغيير mtime/size → إعادة حساب.
- **الملفات:** `content_cache.py` + `file_inventory.py` + `ocr_service.py` + `ai_engine.py` (وصل).
- **القبول:** مسح ثانٍ لعينة اصطناعية بلا استدعاءات تجزئة/استخراج جديدة (spy)؛ ملف معدّل يُعاد حسابه؛ حساس لا يُكاش؛ سقف حجم + TTL بنمط `_backup_file`.

### D7 — إكمال محرك القواعد: rename + قوالب وجهة + شروط العمر *(محجوب حتى #95)*
- **الموجود:** `rule_schemas.py` (12 حقل شرط، 6 إجراءات، target ثابت)، SafeMover، UndoEntry.
- **الفجوة المؤكدة:** لا rename، لا قوالب `{year}/{month}/{name}/{ext}/{parent}`، لا حقل عمر/تاريخ.
- **التنفيذ:**
  1. إجراء `RENAME` جديد = move داخل نفس المجلد (يعيد استخدام SafeMover+UndoLog كاملاً — لا مسار جديد).
  2. محلل قوالب `resolve_template(target, metadata)` مع تعقيم فواصل المسارات + NFC للأسماء العربية.
  3. حقلا شرط: `file_age_days` (رقمي من mtime) و`exif_date_range` (ISO من→إلى) عبر `metadata_extractor` خلف الحاجز.
- **الملفات:** `rule_schemas.py` + `rule_engine.py` + `rules/default_rules.yaml` (مثالان معطلان).
- **القبول:** قالب `{year}/{month}` يوجّه صورة EXIF 2024-06 → `Pictures/2024/06`؛ rename يُتراجع عنه؛ اسم فيه `../` يُرفض؛ ملف حساس لا يُفتح لاستخراج التاريخ؛ قواعد YAML القديمة تعمل كما هي.

### D3 — شروط `content_regex` في محرك القواعد *(محجوب حتى #95 — يُدمج مع D7)*
- **الموجود:** `rule_schemas.py` + `rule_engine.py` + `metadata_extractor.py` (EXIF خلف الحاجز).
- **الفجوة:** لا مطابقة Regex داخل المحتوى.
- **التنفيذ:** حقل شرط جديد `content_regex` (نص عبر كاش D2، سقف طول 100KB، رفض regex غير صالح عند التحميل). ملف حساس/محجوب → الشرط False بلا فتح. توافق خلفي كامل مع YAML القائم.
- **القبول:** قاعدة «فاتورة» تنطبق على PDF اصطناعي؛ حساس → False بلا قراءة؛ regex تالف → خطأ تحميل واضح؛ القواعد القديمة تعمل كما هي.

### D1 — اقتراحات إعادة تسمية بالـAI *(القيمة الأعلى للمستخدم)*
- **الموجود:** `ai_engine.py` (خلف الحاجز)، `preferences_panel.py` (قبول/رفض/تصحيح — تعلم فقط، صفر عمليات ملفات)، `preference_engine.py`، Ollama (`src/ai/classifier.py`).
- **الفجوة:** لا مصدر AI يغذي لوحة الاقتراحات باقتراح اسم وصفي.
- **التنفيذ:** دالة `suggest_rename(path)` في `ai_engine.py`: حاجز → استخراج نص (المستخرج القائم) → Ollama بصيغة JSON `{name, category, summary, confidence}` → تعقيم الاسم (رفض فواصل المسارات — حارس `file_handler` القائم) → اقتراح يُعرض في اللوحة. التنفيذ يبقى عبر RuleEngine dry-run → SafeMover. وضع LIGHTWEIGHT/غياب Ollama = no-op أنيق.
- **الملفات:** `src/core/ai_engine.py` + `src/desktop/panels/` (توسيع القائمة) + نقطة API في `src/api/server.py`.
- **القبول:** 6 اختبارات — mock Ollama يعيد اقتراحاً؛ ملف حساس لا يُفتح أبداً؛ اسم يحوي `../` يُرفض؛ Ollama مطفأ → رسالة واضحة بلا انهيار؛ القبول لا ينقل ملفاً؛ الكاش يمنع إعادة التحليل (D2).

### D8 — طبقة تقييد الـAI: Whitelist + وضعان + تلميحات التفضيلات *(يغذي D1)*
- **الموجود:** `ai_engine.py` + `preference_engine.py` (قواعد مستقرة provisional→stable) + Ollama.
- **الفجوة:** لا قيد مستخدم على فئات الـLLM ولا وضع تصنيف.
- **التنفيذ:** `WhitelistConfig` (JSON محلي بنمط preference_store): `allowed_categories` + `allowed_subcategories` لكل فئة (smart branching) + `mode: refined|consistent`. يُمرر كقيد في prompt، والناتج خارج القائمة → إعادة محاولة واحدة مشددة ثم رفض مهذب. التلميحات = قواعد PreferenceEngine المستقرة فقط (لا جدول `learned_decisions` جديد).
- **الملفات:** `ai_engine.py` + مخزن whitelist صغير + إعدادات.
- **القبول:** whitelist ["مالية","عمل"] لا يمرر فئة خارجها؛ وضع consistent يوحد الفئات؛ LIGHTWEIGHT/غياب Ollama → no-op؛ صفر نصوص ملفات في السجلات.

### D9 — الجسر الموحد orchestrator (لحظة «Intelli»)
- **الموجود:** rule_engine + ai_engine + dry_run_reporter + اللوحات.
- **الفجوة:** لا تدفق واحد «قواعد أولاً → AI لغير المطابق → طابور مراجعة واحد».
- **التنفيذ:** دالة `organize_folder` في `src/core`: لكل ملف (خلف الحاجز): محرك القواعد أولاً (حتمي، سريع) → لا مطابقة؟ اقتراح AI (D1+D8) → PlannedAction موسوم بالمصدر (`rule|ai`) → تقرير dry-run القائم → مراجعة → SafeMover. لا تنفيذ تلقائي إطلاقاً.
- **القبول:** مجلد مختلط ينتج اقتراحات بالمصدر الصحيح لكل ملف؛ رفض اقتراح لا ينفذ شيئاً؛ التراجع يعيد كل شيء؛ ملف حساس محجوب في المسارين.

### D4 — التكرار القريب للصور (phash) *(قابل للتوازي)*
- **الموجود:** `duplicate_detector.py` (SHA-256 تام + تشابه دلالي embedding) + نقاط `/api/duplicates` الثلاث (scan/preview-deletion/export-csv — PR #100).
- **الفجوة:** صور نفس المشهد بدقات/ضغط مختلف لا تُكشف (التشابه الحالي semantic، لا إدراكي).
- **التنفيذ:** تبعية اختيارية `imagehash` في extra جديد `[similar-images]`؛ تجميع بمسافة Hamming ≤ عتبة (union-find)؛ الناتج تقرير + وسم `near_duplicate` فقط. أي إزاحة = عزل عبر SafeMover بموافقة صريحة — لا حذف.
- **الملفات:** `duplicate_detector.py` + `setup.py` (extra) + تصدير CSV عبر action_log القائم.
- **القبول:** 3 نسخ متطابقة + نسخة مصغّرة → مجموعة تامة ومجموعة قريبة منفصلتان؛ صورة حساسة تُتخطى بلا فتح؛ صفر إجراءات تدميرية؛ غياب imagehash → تعطيل أنيق للميزة.

### D10 — تحسينا المراجعة والمراقبة
- 1) عتبة تحديد مسبق في واجهة المراجعة: ثقة ≥ عتبة → checkbox محدد مسبقاً (لا تنفيذ تلقائي أبداً).
- 2) وضع watcher «اقتراح فقط»: الملفات الجديدة تدخل طابور معلق بإشعار بدل أي تنفيذ — يُتحقق أولاً من سلوك `watcher.py` الحالي ويُوثق.
- **القبول:** اقتراح عالي الثقة يصل محدداً مسبقاً؛ إسقاط ملف في مجلد مراقب لا يغير أي شيء على القرص.

### D11 — CLI غير تفاعلي (حقيقي)
- **الموجود المؤكد:** `cli.py` صدفة تفاعلية، و`scan` فيها يسرد الملفات فقط ولا يشغّل المحرك.
- **التنفيذ:** أوامر فرعية: `intellifile scan <dir> --dry-run [--json]` تشغّل D9 الفعلي وتطبع/تصدر الخطة؛ `--ruleset path`؛ لا `--apply` في الجولة الأولى (التنفيذ يبقى عبر الواجهة/المراجعة).
- **القبول:** أمر واحد على مجلد اصطناعي يخرج JSON خطة مطابق لنتيجة الواجهة؛ exit code غير صفري عند خطأ.

### D6 — ARCHITECTURE.md + ADRs ✅ *(منجز في نفس PR هذا الاعتماد)*
- **المنجز:** [docs/ARCHITECTURE.md](ARCHITECTURE.md) (مخطط Mermaid: API↔core↔desktop/web، تدفق scan→dry-run→review→SafeMover→undo، جدول المخازن الفعلية) + [docs/adr/](adr/) — 0001 (تضارب الوجهة، قائم مسبقاً) + 0002–0006 الجديدة.
- **القبول:** مطور جديد يفهم البنية من الوثيقة وحدها؛ روابط من README.

## ترتيب التنفيذ

```
D5 → D2 → D7 → D3 → D1+D8 → D9 → D4 → D10 → D11 → D6 ✅
(كل بند Draft PR مستقل؛ D4 وD6 قابلان للتوازي؛ D7/D3 بانتظار حسم #95)
```

## ما لا يُنفذ (مرفوض صراحة من الخطط الخارجية — قائمة ملزمة)

من خطة DeepSeek (الأجزاء 0–6 و7–14):
- الأجزاء 0/1 (مراجعة/تراجع/جدول operations) — موجودة أقوى: UndoLog (بعقد استرداد ثلاثي الحالات `requires_recovery`) + ActionLog + SafeMover.
- جدول `rules` جديد — موجود: `rule_schemas`. جدول `ai_results` بـSQLAlchemy — يُستبدل بكاش D2.
- CI المقترح (checkout@v4 / setup-python@v5 / cov-70 / حاوية Ollama بلا أوزان) — انحدار عن القائم (fail-closed + mocks).
- `delete` بتأكيد — يخالف سياسة #66. Alembic — يخالف نمط stdlib. شجرة `backend/app` — تخالف البنية.
- استرداد 13.3 الساذج — الموجود أقوى (عقد `requires_recovery`)؛ الفجوة الوحيدة: فحص temp يتيم عند الإقلاع (اختياري ضمن D5).

من خطة D.1–D.15 (الرابط الثاني):
- شجرتا `services/ai_file_sorter/` و`services/s_organizer/` — تكرار.
- جدول `learned_decisions` — PreferenceEngine أقوى (3 جلسات مستقلة، provisional→stable، نطاق file>dir>global).
- مخطط `UnifiedRule` جديد ونموذج `OperationProposal` موازٍ لـPlannedAction — تكرار.
- مقترحات حذف المكررات — تخالف #66 (الوسم/العزل فقط).

من سكيما Knowledge Base (الوثيقة د):
- منطق `training_eligible=false` بعد التدريب — يسبب نسياناً كارثياً؛ البديل المعتمد: تدريب تراكمي + جدول ربط `trained_in_batch` (سجل تاريخ لا استبعاد) — انظر سكربت الترحيل الموثق في المراجعة.
