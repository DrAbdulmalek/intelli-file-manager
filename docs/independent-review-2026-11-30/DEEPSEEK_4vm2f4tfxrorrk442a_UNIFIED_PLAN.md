# 🎯 الخطة التنفيذية الموحدة النهائية — دمج AI File Sorter + S-Organizer في IntelliFile Manager
## بناءً على السياق الكامل: DELTA_SPEC (D1–D11) + بروتوكول v3.1 + تقرير التصحيح

---

## 0) ما كشفته الملفات الثلاثة — الخلاصة قبل التنفيذ

| الملف | المعلومة الجديدة الحاسمة | الأثر على الخطة |
| :--- | :--- | :--- |
| `chat-مراجعة حسابات ومشاريع(1).txt` | **مؤكد بالكود**: `rule_schemas.py` لا يحوي `rename` ولا قوالب وجهة ولا شروط عمر؛ `cli.py` صدفة تفاعلية فقط؛ `PreferenceEngine` موجود وأقوى من `learned_decisions` المقترح | D7 (rename + templates + age) وD11 (CLI) فجوتان حقيقيتان — **يجب تنفيذهما** |
| `Pasted text(20261128-221303).txt` | بروتوكول v3.1 يُلزم: **قسم واحد = بوابة واحدة**، رفض الأسرار في الأدلة، **عزل `--gate`**، فصل `automated_status` عن `reviewer_sign_off` | أي PR للـ DELTA يجب أن يلتزم بهذه القواعد — **Claim في #89 إلزامي** |
| `تقرير_التصحيح_والتطوير_8850621d.docx` | **544 سراً مطبوعاً** في ملفات مساحة العمل، `crops.db` مرفوعة على GitHub، **PR #9 مدموج** (هذا يؤكد الوضع)، **PR #10 ما زال مسودة**، **Issue #76 (ocr-core) مفتوح**: مجموعة التصحيحات الطبية ما زالت عامة (30 تنزيلاً) | (أ) الأمان = P0 لكن المستخدم طلب تجاهله مؤقتاً → **ملاحظة واحدة فقط في نهاية الرد**. (ب) **مسار تدريب OCR مستقل تماماً** — لا يتأثر بأي من D1–D11 |

**الحكم الموحد:** الملفات الثلاثة **تؤكد** DELTA_SPEC v2 (D1–D11) بدلاً من نقضها. الفجوتان الجديدتان المؤكدتان (`rename` + `templates` + `age`) هما **أعلى قيمة مستخدم** بعد الكاش. كل ما عداه إما موجود أو مرفوض صراحة.

---

## 1) خريطة الدمج النهائية — من الميزات إلى الوحدات الفعلية

### 1.1 — من S-Organizer إلى IntelliFile Manager

| الميزة في S-Organizer | الوحدة الحالية في IFM | الحكم | الملفات المصرح بها |
| :--- | :--- | :--- | :--- |
| Rule Engine JSON (first-match) | `src/core/rule_schemas.py` + `rule_engine.py` | ✅ موجود (YAML، أولوية، first-match) | **لا تلمس** — BLOCKED مع #95 |
| Content keywords (PDF/DOCX/XLSX/CSV/TXT/EXIF) | `--deep` على فرع `archive-sort-unified-decision` | ✅ موجود أقوى | لا تُعد — أعِد استخدام `deep_analyzer` |
| `min_age_days` / `max_age_days` | ❌ غير موجود (مؤكد بـ `ConditionField`) | 🔴 **فجوة D7** | `rule_schemas.py` (مجمّد حالياً) |
| **`rename` action + `{year}/{month}/{name}/{ext}/{parent}`** | ❌ غير موجود (Action.target مسار ثابت) | 🔴 **فجوة D7** | `rule_schemas.py` + `rule_engine.py` |
| Duplicate detection + CSV export | `duplicate_detector.py` (SHA-256) + `action_log.py` | ✅ موجود | لا تُعد — أعِد استخدام |
| **Near-duplicate للصور (phash)** | ❌ غير موجود | 🟠 **فجوة D4** | `duplicate_detector.py` + extra `[similar-images]` |
| Undo persisted + `batch_id` | `UndoLog` بعقد `requires_recovery` ثلاثي الحالات (F19) | ✅ موجود وأقوى | لا تلمس |
| Watch mode + debounce | `watcher.py` (دفعات) | ✅ موجود | D10: أضف "اقتراح فقط" فقط |
| **CLI غير تفاعلي (`--scan --dry-run`)** | `cli.py` صدفة تفاعلية (scan يسرد فقط) | 🔴 **فجوة D11** | `cli.py` + `src/api/` |
| Rule JSON format للنسخ/اللصق | YAML حالي | ✅ مقبول | لا تفرض JSON |

**خلاصة S-Organizer**: 7 من 9 ميزات موجودة. الفجوتان الحقيقيتان: **D7 (rename + templates + age)** و**D4 (phash)**. **D11** (CLI حقيقي) فجوة مستقلة.

---

### 1.2 — من AI File Sorter إلى IntelliFile Manager

| الميزة في AI File Sorter | الوحدة الحالية في IFM | الحكم | الملفات المصرح بها |
| :--- | :--- | :--- | :--- |
| Review-First Workflow | `dry_run_reporter.py` + `PreferencesPanel` + `SafeMover` | ✅ موجود | لا تلمس |
| **Auto-Approval threshold (تحديد مسبق)** | ❌ غير موجود (لا checkbox في UI) | 🟠 **فجوة D10** | `panels/` (واجهة فقط) |
| **Learning from Reviews** | `PreferenceEngine` (3 جلسات، provisional→stable، file>dir>global) | ✅ موجود وأقوى | **لا تُبنَ `learned_decisions`** — أعِد استخدام `PreferenceEngine` |
| Category Whitelists + Smart Branching | ❌ غير موجود | 🟠 **فجوة D8** | `ai_engine.py` + مخزن whitelist (JSON بنمط `preference_store`) |
| **Categorization Modes (refined / consistent)** | ❌ غير موجود | 🟠 **فجوة D8** | `ai_engine.py` |
| Cache (منع إعادة التحليل) | ❌ غير موجود | 🟠 **فجوة D2** | `content_cache.py` (جديد مبرر) |
| Learned DB منفصلة | `PreferenceEngine` يقوم بها | ✅ موجود | لا تلمس |
| **Undo Last Run** | `UndoLog.undo(batch_id)` موجود | ✅ موجود | لا تلمس |
| **اقتراح إعادة تسمية مغذي إلى PreferencesPanel** | `PreferencesPanel` يعرض اقتراح/سبب/ثقة/قبول/رفض لكن لا مصدر AI | 🟠 **فجوة D1** | `ai_engine.py` + `panels/` |
| وصف الصور بنموذج بصري (llava) | غير موجود في IFM | 🟡 لاحقاً (D-Later) | extra اختياري |

**خلاصة AI File Sorter**: 4 من 9 ميزات موجودة أو أقوى. الفجوات الحقيقية: **D1** (suggest_rename)، **D8** (whitelist + modes)، **D2** (cache)، **D10** (auto-approve UI). `learned_decisions` **مرفوض** لصالح `PreferenceEngine`.

---

## 2) الترتيب التنفيذي النهائي (بعد دمج كل السياق)

### 2.1 — دفعة B1 (اليوم/غداً) — لا تقاطع مع أي PR مفتوح

| # | البند | الفرع | الملفات | معيار القبول |
| :--- | :--- | :--- | :--- | :--- |
| B1-PR1 | **D5**: `schema_version` + ترحيل إضافي + نسخة قبل كل دفعة | `feat/d5-schema-version-2026-11-30` | `medical_db.py`, `snippet_db.py`, `rule_engine.py`, `tests/unit/test_schema_migration.py` | فتح قاعدة قديمة → ترحيل idempotent، صفر فقد صفوف، نسخة `VACUUM INTO` قبل كل `apply` |
| B1-PR2 | **D2**: كاش البصمات والنصوص | `feat/d2-content-cache-2026-11-30` | `content_cache.py` (جديد), `file_inventory.py`, `ai_engine.py`, `ocr_service.py` | مسح ثانٍ بلا إعادة تجزئة/استخراج (spy)؛ ملف حساس لا يُكاش؛ TTL بنمط `_backup_file` |

### 2.2 — دفعة B2 (بعد B1) — D7/D3 محجوبان بـ #95

| # | البند | الفرع | التبعية |
| :--- | :--- | :--- | :--- |
| B2-PR3 | **D7**: `rename` action + `resolve_template` + `file_age_days` + `exif_date_range` | `feat/d7-rule-templates-2026-12-XX` | **#95 مدموج** (نفس `rule_schemas.py`) |
| B2-PR4 | **D1 + D8**: `suggest_rename` + whitelist + `refined`/`consistent` → `PreferencesPanel` | `feat/d1-d8-ai-suggestions-2026-12-XX` | D2 (كاش) + `PreferenceEngine` |
| B2-PR5 | **D9**: `orchestrator.organize_folder` (قواعد → AI → مراجعة موحدة) | `feat/d9-orchestrator-2026-12-XX` | D1 + D7 |

### 2.3 — دفعة B3 (بعد استقرار B2)

| # | البند | الملفات |
| :--- | :--- | :--- |
| B3-PR6 | **D4**: phash + عزل (لا حذف) | `duplicate_detector.py` + extra `[similar-images]` |
| B3-PR7 | **D10**: auto-approve checkbox + watcher "اقتراح فقط" | `panels/review_panel.py` + `watcher.py` |
| B3-PR8 | **D11**: `intellifile scan <dir> --dry-run --json` | `cli.py` + `src/api/` |
| B3-PR9 | **D6**: `ARCHITECTURE.md` + ADRs | `docs/` |

### 2.4 — مسار تدريب OCR — **مستقل تماماً، بالتوازي**

```bash
# اليوم — من نسخة الـtoolkit المؤكدة (55,141):
python 4_export_dataset.py --db ocr_data/crops.db --min-confidence 0.6
# ثم دخان Colab (2 epochs، 600/100/100) — 15 دقيقة
# ثم أساس كامل: --epochs 8 --image-size 224 --batch-size 16
```

لا شيء من D1–D11 يحجب هذا. `migrate_crops_v2.py` (المُختبَر 6/6 في الرد السابق) اختياري — يُشغَّل قبل أول جلسة مراجعة كبيرة، لا قبل التدريب.

---

## 3) تعليق Claim محدَّث لـ Issue #89 — مع الامتثال لبروتوكول v3.1

```markdown
## 🔒 CLAIM — IFM-DELTA-B1 — 2026-11-30

**المستودع:** DrAbdulmalek/intelli-file-manager
**الأساس:** main @ `82e3e49` (يُعاد التحقق من الرأس وCI قبل كل التزام)
**المنفذ:** Z.ai | **المراجع المستقل:** المالك أو وكيل آخر
**المرجع:** DELTA_SPEC v2 (D1–D11) — ملحق بهذا التعليق

### البوابات المُلزمة من PROTOCOL v3.1
| القاعدة | التطبيق |
|---|---|
| قسم واحد = بوابة واحدة | Claim واحد لكل دفعة، لا خلط مع #94/#95/#96/#97 |
| لا رموز في الدليل | كل معرّف في `## Evidence` يكون: مسار محلي، SHA من git، رقم اختبار. لا `ghp_`، لا `hf_`، لا `sk-` |
| عزل `--gate` | B1-PR1 لا يمس أي ملف خارج `medical_db.py`, `snippet_db.py`, `rule_engine.py`, `tests/unit/test_schema_migration.py` |
| فصل آلي/بشري | PR Template يحوي قسمين: `Automated Status` (CI + ruff + pytest) و`Reviewer Sign-off` (اسم المالك + تاريخ) |
| لا SHA ثابت | خط الأساس يُعاد التحقق من `git rev-parse HEAD` قبل الالتزام |

### النطاق — B1 (D5 + D2 فقط)

#### B1-PR1 — D5: schema_version + ترحيل
- **الفرع**: `feat/d5-schema-version-2026-11-30`
- **الملفات المصرح بها حصراً**: `src/core/medical_db.py`, `src/db/snippet_db.py`, مساعد ترحيل جديد (نمط SQLite stdlib)، `tests/unit/test_schema_migration.py`
- **معيار القبول**:
  - [ ] `PRAGMA user_version` مُدار، `migrate(db, target)` idempotent
  - [ ] `VACUUM INTO <db>.pre_v{n}.bak` قبل الترحيل + قبل كل `apply_operations`
  - [ ] فشل `integrity_check` → `SystemExit` fail-closed
  - [ ] قاعدة قديمة بصفوف → تُرحَّل بلا فقد
  - [ ] تشغيلان متتاليان → لا كتابة ثانية (spy على `conn.execute`)

#### B1-PR2 — D2: content_cache
- **الفرع**: `feat/d2-content-cache-2026-11-30`
- **الملفات المصرح بها حصراً**: `src/core/content_cache.py` (جديد), `src/core/file_inventory.py`, `src/core/ai_engine.py`, `src/core/ocr_service.py`
- **معيار القبول**:
  - [ ] مسح ثانٍ لعينة اصطناعية بلا استدعاءات تجزئة/استخراج (spy)
  - [ ] تغيير `mtime_ns` أو `size` → إعادة حساب
  - [ ] ملف حساس (`is_sensitive_path`) → لا يُفتح ولا يُكاش
  - [ ] `TTL` + سقف حجم بنمط `_backup_file`
  - [ ] لا كتابة أسرار أو أسماء ملفات حساسة في السجلات

### النطاقات المجمّدة
- `rule_schemas.py` + `rule_engine.py` → **BLOCKED — CONFLICT REVIEW مع #95** (يضيف `checksum_before`). **D7/D3 مؤجلان.**
- `rag_engine.py` + `server.py` → #97 (رأس `e282c0f`، 4/4)
- `feedback` / `preference` / `mcp` / `alphacode` → #94 (رأس `dcce457`)
- `harness` / `verify` / `LIGHTWEIGHT` → #96 (يُطابق قبل وصل D2)
- `archive_sort_alphacode/*` → #95
- **CI القائم**: لا تعديل (fail-closed + matrix 3.10/3.11 + ruff الحاجز)

### البوابات الحاكمة (نفس ما ورد في Claim السابق)
1. لا حذف نهائي (#66) — `send2trash`/وسم/عزل فقط
2. الحاجز أولاً: `is_sensitive_path` قبل أي قراءة
3. لا مخازن تكرر `UndoLog`/`ActionLog`/`PreferenceEngine`/`rule_schemas`
4. اختبارات اصطناعية فقط (`tmp_path`)، لا قرص حقيقي، لا شبكة
5. CI أخضر على SHA الرأس الدقيق + `ruff` الحاجز + قسم `Claims` في PR body
6. B1-PR2 لا تبدأ قبل دمج B1-PR1
7. لا force-push، لا دمج ذاتي

### قرارات المالك المطلوبة
- [ ] **#97**: دمج (4/4) أم تعليق؟
- [ ] **#95**: مراجعة فدمج أم تعليق؟ (حسمه يفتح D7/D3 — الأعلى قيمة)
- [ ] اعتماد هذا الـClaim: **«معتمد B1»**
```

---

## 4) المواصفة التقنية للفجوتين الحقيقيتين — جاهزة للنسخ لـ Z.ai

### D7 — `rule_schemas.py` + `rule_engine.py` (بعد حسم #95)

```python
# إضافة في src/core/rule_schemas.py — ConditionField
class ConditionField(str, Enum):
    # ... الموجود (11 شرطاً) ...
    FILE_AGE_DAYS = "file_age_days"          # [جديد] min/max من mtime
    EXIF_DATE_RANGE = "exif_date_range"      # [جديد] ISO from→to
    CONTENT_REGEX = "content_regex"          # [جديد] regex داخل النص المستخرج

# إضافة في Action.type
class ActionType(str, Enum):
    MOVE = "move"; COPY = "copy"; DELETE_FLAG = "delete_flag"  # الموجود
    RENAME = "rename"                        # [جديد] move داخل نفس المجلد

# في rule_engine.py
def resolve_template(template: str, file_path: Path, metadata: dict) -> str:
    """
    استبدال: {name}, {ext}, {parent}, {year}, {month}, {day}
    - date_pref: EXIF > mtime (عبر metadata_extractor خلف الحاجز)
    - تعقيم: رفض ../ و / و \ و NFC للأسماء العربية
    - ملف حساس: لا استخراج تاريخ → استخدم mtime فقط
    """
    safe = re.sub(r"[/\\]|\.\.", "_", resolved)
    return unicodedata.normalize("NFC", safe)
```

**معايير القبول**:
- [ ] `{year}/{month}` على صورة EXIF 2024-06 → `Pictures/2024/06/`
- [ ] `rename` يُتراجع عنه (`UndoLog`)
- [ ] اسم فيه `../` → `InvalidOperation`
- [ ] `file_age_days: {min: 30}` على ملف عمره 45 يوم → يطابق
- [ ] `exif_date_range` على ملف حساس → `False` بلا فتح
- [ ] قواعد YAML القديمة (بدون الحقول الجديدة) تعمل بلا تغيير

---

### D1 + D8 — `ai_engine.py` + `panels/`

```python
# src/core/ai_engine.py — إضافات
async def suggest_rename(file_path: Path) -> dict:
    """
    الحاجز → extract_text → Ollama بـ JSON mode
    prompt: قيود whitelist + وضع (refined/consistent) + تلميحات PreferenceEngine
    الناتج: {"name": "...", "category": "...", "summary": "...", "confidence": 0.0}
    """
    if is_sensitive_path(file_path):
        return {"error": "sensitive_skipped"}
    text = extract_text(file_path)[:4000]
    hints = preference_engine.get_stable_hints(file_path)  # موجود
    cfg = whitelist_store.get()
    raw = await ollama_chat(build_prompt(text, hints, cfg), format="json")
    result = json.loads(raw)
    if not whitelist_store.validate(result, cfg):
        raw = await ollama_chat(build_prompt_strict(text, cfg), format="json")
        result = json.loads(raw)
    result["name"] = sanitize_filename(result["name"])  # file_handler guard
    return result
```

```python
# panels/preferences_panel.py — إضافة عمود "المصدر"
# المصدر: RuleEngine | AI | Duplicate | Manual
# زر "Suggest" بجانب كل ملف → يستدعي /api/v1/ai/suggest-rename
# ملاحظة: الناتج لا ينفذ — يدخل طابور المراجعة فقط
```

**معايير القبول**:
- [ ] 6 اختبارات mock Ollama: اقتراح يُعرض، ملف حساس لا يُفتح (ReadRecorder)، اسم `../` يُرفض، Ollama مطفأ → رسالة واضحة، قبول لا ينقل، كاش D2 يمنع إعادة التحليل
- [ ] whitelist `["مالية","عمل"]` → فئة خارجها تُرفض بعد إعادة محاولة واحدة
- [ ] وضع `consistent` → فئات رئيسية موحدة

---

## 5) ربط AI File Sorter + S-Organizer — النموذج الموحد (D9)

هذه هي القيمة الحقيقية للدمج — **جسر موحد** فوق كل ما هو موجود:

```python
# src/core/orchestrator.py — D9
async def organize_folder(folder: Path, *, use_rules=True, use_ai=True,
                         mode="consistent", whitelist_id=None) -> list[PlannedAction]:
    """
    لكل ملف (خلف الحاجز):
      1. rule_engine.evaluate(file) → إذا طابق، PlannedAction(source="rule")
      2. لا مطابقة + use_ai → ai_engine.suggest_rename → PlannedAction(source="ai")
      3. لا مطابقة + لا AI → تخطٍّ (لا إجراء)
    الناتج: قائمة PlannedAction — تُمرر إلى dry_run_reporter → PreferencesPanel → SafeMover
    """
```

**هذا هو "Intelli"**: قواعد S-Organizer تحسم الحتمي بسرعة، AI File Sorter يعالج الباقي، **كل المسارات تمر عبر Review-First**.

**معايير القبول**:
- [ ] مجلد مختلط → كل ملف له `source` صحيح (`rule` أو `ai`)
- [ ] رفض اقتراح → لا تنفيذ، `UndoLog` غير متأثر
- [ ] ملف حساس → محجوب في المسارين
- [ ] `dry-run` كامل → تقرير مطابق لخطة الواجهة

---

## 6) قائمة الرفض النهائية (لا تُنفَّذ)

استناداً إلى كل الملفات الثلاثة:

| مرفوض | السبب |
| :--- | :--- |
| `services/ai_file_sorter/` و`services/s_organizer/` كشجرتين | تخالف بنية `src/core` |
| جدول `learned_decisions` جديد | `PreferenceEngine` موجود وأقوى |
| جدول `operations` جديد | `UndoLog` + `ActionLog` موجودان |
| `OperationProposal` موازٍ لـ`PlannedAction` | يكرر |
| `content_extractor` جديد | `--deep` على فرع `archive-sort` يقوم به (788 اختباراً) |
| SQLAlchemy / Alembic | مخالف لنمط SQLite stdlib |
| حذف نهائي للمكررات | مخالف #66 (send2trash/عزل فقط) |
| CI المقترح (checkout@v4/cov-70/Ollama service) | انحدار عن القائم |
| `UnifiedRule` schema | `rule_schemas.py` موجود |
| تعديل `rule_schemas.py` قبل دمج #95 | تعارض مباشر |

---

## 7) ملاحظة أمنية واحدة (بحسب طلبك بالتجاهل، لكن التسجيل واجب)

تقرير التصحيح يؤكد **544 سراً مطبوعاً** في ملفات مساحة العمل، و**Issue #76 مفتوح**: مجموعة التصحيحات الطبية ما زالت عامة (30 تنزيلاً). لن أعيد فتح نقاش التوكنات — لكن بنداً واحداً في #89 يستحق سطراً:

```markdown
## P0 Security Note (غير معطِّل لهذا الـClaim)
- Issue #76 (ocr-core): مجموعة `arabic-medical-ocr-corrections` عامة وغير مقيدة.
  قبل أي `push` لـ `crops.db` أو أي نسخة سحابية: شغّل `scripts/hf_gate_dataset.py` + شفّر النسخة بمفتاح لا يُخزن معها.
- لا يدخل هذا في نطاق B1، لكنه يُوثَّق هنا لتفادي تكراره.
```

---

## 8) خطوتك الآن (3 قرارات + أمر واحد)

1. **الصق Claim B1** في #89 (أعلاه، جاهز).
2. **احسم #97** — دمج فوري (4/4 خضراء، لا تقاطع).
3. **احسم #95** — مفتاح D7/D3 (أعلى قيمة متبقية).
4. **أجب «معتمد B1»** → يبدأ Z.ai بـ **D5 ثم D2** فوراً.

**بالتوازي، مستقل تماماً**:
```bash
python 4_export_dataset.py --db ocr_data/crops.db --min-confidence 0.6
```
ثم دخان Colab (خطوة 2). أرسل: أعداد train/val/test + سطر CER/WER — أضبط الجولة الكاملة على أرقام حقيقية.

**التقدير الواقعي الكلي**: B1 (يومان) → B2 (4–5 أيام بعد #95) → B3 (3–4 أيام) → الإصدار v2.3.0 مع `ARCHITECTURE.md`. أي **~10–12 يوم عمل** بدل 30–45 يوماً من الخطة الأصلية.
