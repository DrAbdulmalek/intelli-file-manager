# تقرير بناء التطبيق الموحد — intelli-file-manager v1 (فرع feat/unified-app-v1)

**التاريخ:** 2026-12-05 03:19–04:00 · **الأساس:** main `e4da2cb9` (متحقق) ·
**الحالة:** حمولة جاهزة في `staging/` + 19 باتشاً متحققاً — **لكن الفرع
والالتزام والاختبار الكامل على المستودع محظورة مؤقتاً** (انظر §1 أولاً).

## 1. ⚠️ ما الذي منع إكمال البناء على المستودع نفسه

أثناء الاستنساخ رفضت آلية السلامة محتوى المستنسخة (execution-risk check):
يُسمح بقراءة الملفات قراءةً عادية فقط، ويُمنع تشغيل `git` أو الاختبارات أو
البناء أو التثبيت أو التحرير داخلها، ويُمنع نسخ ملفاتها. لذلك:

- **لم يُنشأ الفرع** `feat/unified-app-v1` ولم يُلتزم أي شيء، ولم تُولَّد
  `patches/` من `git diff` — بل من `diff -u /dev/null` للملفات الجديدة
  (متحقق منها: الـ19 باتشاً تمر `git apply --check` وتُطبَّق نظيفاً).
- **لم تُشغَّل اختبارات المستودع الكاملة** (`tests/unit`) — بل شُغّلت
  الحمولة في `staging/` (انظر §5).
- **لم تُعدَّل ملفات المستودع** (README/CHANGELOG/pyproject) — تعديلاتها
  كمواصفات تحرير دقيقة في §7 ليطبقها الوكيل الرئيسي بعد الموافقة.

**المطلوب من المستخدم (سؤال واحد):** هل يوافق على تشغيل أوامر `git`
والاختبارات والبناء على هذه المستنسخة بالذات (`~/workspace/intelli-file-manager-app/repo`،
فرع main `e4da2cb9` من `DrAbdulmalek/intelli-file-manager`)؟ بعد الموافقة
تُنفَّذ خطوات §8 حرفياً. بدونها تبقى الحمولة في `staging/` + `patches/`.

> ملاحظة: المستنسخة نفسها موجودة وسليمة في `repo/` (على main، بلا أي تعديل).
> لم يُحذف أو يُغيَّر فيها شيء.

## 2. ما تحققت منه قبل البناء (قراءة فقط)

| البند | النتيجة |
|---|---|
| main HEAD | `e4da2cb9` — "feat(inventory): جرد قابل للاستئناف..." |
| فرع `feat/archive-sort-unified-decision` | **موجود** عن بُعد، لكن رأسه `83b72b8c` (2026-12-01) |
| الالتزام المزعوم `adea7a1` (AlphaCode) | **404 — غير موجود على GitHub** (لم يُدفع). ادعاء الجلسة الليلية غير متحقق (تحقق موازٍ جارٍ) |
| SmartMerge (`src/core/smart_merge.py`) | **غير موجود**: لا في main ولا في الفرع (سرد الشجرة + بحث كود 0 نتيجة) — الوحدة الأصلية (2026-12-02) محلية فقط على Manjaro |
| SortDriver | **غير موجود على GitHub إطلاقاً** (بحث كود 0 نتيجة) — بناه AlphaCode محلياً 2026-12-04 فقط |
| `SafeMover.move` الحقيقي | `move(source, destination, *, verify_checksum, move_sidecar, overwrite, on_conflict) -> MoveResult`؛ الحقول `success` / `checksum_after` / `error` / `final_path` — **لا يوجد `ok` ولا `sha256`** |
| `RuleEngine` الحقيقي | `RuleEngine(ruleset)`؛ `dry_run(records, *, base_dir)`؛ `execute(plan, *, undo_log_path, ...)`؛ مخططات `rule_schemas.py` مقروءة كاملة |
| `rules/archive_sort_rules.yaml` | مخطط Ruleset بتصنيف عربي من 8 مجلدات (مستودعات_كود...) — **مختلف** عن مخطط `sorted/` الإنجليزي |
| `pyproject.toml` | setuptools + ruff (select E9,F63,F7,F82,F821، طول 120)؛ pytest في `pytest.ini` حصراً |
| بوابة التحقق (AGENTS.md) | `python3 -m pytest tests/unit -q` + `./scripts/verify.sh`؛ عمل على `feat/*` فقط؛ لا force-push |

## 3. ما في الحمولة (`staging/` — تعكس مسارات المستودع)

| ملف الحمولة | المصدر | ملاحظة |
|---|---|---|
| `src/core/sort_engine.py` | حزمة v1 (بايت-ببايت، SHA مطابق) | المحرك القانوني: تطبيع/قرار/تصنيف/فهرس دائم/تراجع |
| `src/core/sort_rules.yaml` | حزمة v1 (بايت-ببايت) | جدول الفئات التنفيذي الوحيد للفرز |
| `src/core/sort_engine_adapter.py` | **جديد** | محوّل SafeMover + مصنع + تحويل إلى DryRunPlan (انظر §4) |
| `src/core/smart_merge.py` | **جديد** | إعادة بناء نظيفة للميزة فوق المحرك (انظر §4) |
| `src/fuel/__init__.py` + `query_forms.py` | **جديد** | مسارات المخطط + دالتا FTS من الوثيقة حرفياً |
| `src/fuel/ocr_sample_measure.py` | سكربت القياس (إعادة تسمية فقط) | `main()` موجود؛ stdlib فقط |
| `src/fuel/schema_v1.sql` + `schema_v1_1_guard.sql` | مخططا الوقود (بايت-ببايت) | |
| `scripts/sort_drive.py` | حزمة v1 (بايت-ببايت) | CLI: inventory/plan/execute/undo |
| `scripts/smart_merge.py` | **جديد** | CLI: dry-run/merge (مكافئ لـ sort_drive --mode merge) |
| `scripts/fuel.py` | **جديد** | CLI: init-db/ocr-sample/query-forms |
| `tests/test_sort_engine.py` | حزمة v1 + **3 أسطر معدلة** | الاستيراد `core.*` ← `src.core.*` (نمط المشروع؛ تجنب ازدواجية الوحدة) |
| `tests/unit/test_sort_engine_adapter.py` | **جديد** | 6 اختبارات (انظر §5) |
| `tests/unit/test_smart_merge.py` | **جديد** | 6 اختبارات |
| `tests/unit/test_fuel_cli.py` | **جديد** | 8 اختبارات |
| `docs/algorithm-v1.md` + `docs/fuel-schema-v1.md` | قاعدة المعرفة (نسخ) | |
| `docs/sort-rules-reconciliation.md` | **جديد** | خريطة القواعد + تتبع كل بند ifm |

**أرقام الوثائق:** استُخدمت الأرقام المتحققة الأخيرة فقط — 31 تقرير EXEC،
21,603 صفاً (21,235 فريدة / 356 تكراراً / 12 تعارضاً)، وdry-run الترجمة
2,685/1,038/43. **لم تُثبَت ادعاءات الجلسة الليلية** (التحقق الموازي جارٍ).

## 4. القرارات المعمارية (مع الأدلة)

### 4.1 المحرك القانوني: `sort_engine.py` — لا طبقة ثانية
لا يوجد SortDriver في المستودع أصلاً ليُقارَن أو يُغلَّف. `sort_engine.py`
هو التنفيذ القانوني الوحيد لـ normalize/decide/classify في الحمولة.
عندما يُزامَن SortDriver المحلي لاحقاً يجب أن يفوَّض إليه (النمط في
`docs/sort-rules-reconciliation.md` والـREADME)؛ ولم تُنشأ وحدة توافق
وهمية لشيء غير موجود في المستودع.

### 4.2 المحوّل — تصحيح موثق لمثال README_SORT_ENGINE.md
مثال المحوّل ذو الـ5 أسطر في README الحزمة كان **خاطئاً**: كتب
`result.ok` و`result.sha256` وهما غير موجودين في `MoveResult`.
المحوّل الصحيح (مقروء من التوقيع الفعلي):
```python
result = self._mover.move(src, dst)
return {"ok": bool(result.success),
        "sha256": result.checksum_after or "",
        "error": result.error or ""}
```
وقرار إضافي: `SafeMover(..., on_conflict="reject")` لا الافتراضي `"suffix"` —
لأن المحرك يحلّ التصادم بنفسه (لاحقة `_sorted2`) ويسجّل `entry.destination`
في سجل النقل؛ إعادة تسمية صامتة إلى `_1` من الناقل كانت ستكذّب السجل.
مع `"reject"` يفشل النقل بصوت عالٍ (`destination_exists (on_conflict=reject): ...`).

### 4.3 SmartMerge: إعادة بناء لا نسخ
الوحدة الأصلية غير متاحة هنا (محلية فقط، §2). `src/core/smart_merge.py`
يعيد بناء الميزة من مواصفتها ولوغاتها فوق `SortEngine` (وضع merge) —
الدلالات مطابقة: القرار الثلاثي، SHA-256، التكرار إلى `_Merge_Duplicates/`،
التعارض بنسختيه، لا حذف، حارس `--all`، نفس صيغة التقارير والسجل.
`scripts/smart_merge.py` مكافئ لـ `sort_drive.py execute --mode merge`
(نفس المحرك والسجل والتقارير) — الاسم فقط يحفظ هوية الميزة.

### 4.4 القواعد: خريطة واحدة لا ملف واحد حرفياً
الملفات الثلاثة لها مخططات ومستهلكون مختلفون (جدول فئات stdlib مقابل
Ruleset بـ conditions/actions)؛ دمجها قسراً يكسر محلليها. التوفيق:
`sort_rules.yaml` هو المرجع الوحيد لتصنيف الفرز، و`docs/sort-rules-reconciliation.md`
يتتبع كل بند من `ifm_sort_rules_v1.yaml` إلى حالته (مطبَّق / معلَّق v1.1 /
موثَّق) — منها: مفتاح الفهرس `(name, size, partial-hash-64KB)` وعلامات
الشجرة البرمجية (`.git`...) معلَّقان كـ v1.1، وربط SafeMover صار متحققاً الآن.

### 4.5 التغليف: لا تغيير في `pyproject.toml` ولا `src/core/__init__.py`
- `pyproject.toml`: إعدادات v1 (ruff select E/F/W/B، طول 100، و`[project]`
  باسم مختلف) كانت ستفشل على كود المستودع الحالي وتتعارض مع `setup.py`؛
  بقي إعداد المستودع كما هو (ruff E9,F63,F7,F82,F821). اختبارات v1 تُجمع
  عبر `pytest.ini` الموجود (testpaths=tests).
- `src/core/__init__.py`: لم تُضف صادرات المحرك إليه (تجنب ربط زمن الاستيراد
  بالوحدات الثقيلة)؛ الاستيراد `from src.core.sort_engine import ...` يعمل بدونه.
  وملف `__init__.py` الأدنى من حزمة v1 **مُستبعَد من staging/patches عمداً** —
  تطبيقه كان سيستبدل `__init__.py` الثقيل للمستودع ويكسر وارداته؛
  الحذف متحقق: الاختبارات تبقى 105 ناجحاً بعد الحذف (حزم نطاق PEP 420).

### 4.6 الوقود (F0–F7): طبقة خفيفة فقط
`init-db` يطبّق v1 ثم v1.1؛ عند غياب sqlite-vec يُزال جدولا vec0 ويُكمل
الباقي (موثق في المخطط). `ocr-sample` تفويض إلى `main()` مع تمرير argv.
`query_forms.py` يمنح دالتي FTS (من الوثيقة حرفياً) بيتاً برمجياً + اختبارات.

## 5. نتائج الاختبار (في `staging/` — بيئة نظيفة، pytest 9.2.0)

| المجموعة | النتيجة |
|---|---|
| `tests/test_sort_engine.py` | **87 ناجحاً، 2 متخطى** — يطابق تحقق حزمة v1 الأصلي (87+2) |
| `tests/unit/` (الجديدة: adapter + smart_merge + fuel) | **18 ناجحاً، 2 متخطى** |
| **المجموع** | **105 ناجحاً، 4 متخطى، 0 فاشل** |
| ruff (انتقاء CI للمستودع E9,F63,F7,F82,F821) | نظيف على كل الملفات الجديدة وملفات v1 |

المتخطيات الأربع مفسرة لا مخفية:
- 2 انحدار (archive-study غير موجود بجانب staging — يعملان فقط حيث الأدلة).
- 2 اختبارا الناقل الحقيقي (SafeMover الحقيقي غير موجود في staging —
  يعملان في بيئة المشروع بعد الموافقة).

**أخطاء وجدتها الاختبارات وأُصلحت أثناء البناء (مسجلة بأمانة):**
1. `_strip_vec0` في `fuel.py` كان يرفض لوجود كلمة vec0 في تعليقات المخطط
   ووصف الإصدار — أُصلح الفحص إلى `USING vec0` فقط + تحقق من عدد الجمل (2).
2. اختبار التعارض: التوأم في مسار نسبي مختلف لا يأخذ لاحقة `_sorted2`
   أصلاً (لا تصادم وجهة) — أُصلحت الشجرة الاختبارية لا الكود.
3. قيد الترخيص في المخطط مفتاح خارجي لا CHECK — والـ FK في SQLite يُفعَّل
   لكل اتصال ولا يُحفظ في الملف. الاختبار فعّل `PRAGMA foreign_keys = ON`
   صراحةً؛ وأُضيف تنبيه بذلك في مخرجات `init-db`. (مقترح v1.2: CHECK
   احتياطي مكرر — لم يُطبَّق لأنه تعديل على مخطط متحقق.)

**ما لم يُختبر بعد (يحتاج بيئة المشروع بعد الموافقة):**
- `tests/unit` الكاملة للمستودع (قد تتأثر بإضافة الملفات الجديدة).
- `./scripts/verify.sh` (أسرار + بوابة pytest).
- اختبارا الناقل الحقيقي + محوّل RuleEngine ضد `rule_schemas` الحقيقية.
- `ruff` الكامل على المستودع بعد الدمج.

## 6. ما لم يُنجز / بقي للمالك

1. الفرع والالتزام والـPR (محظور مؤقتاً — §1).
2. اختبارات المستودع الكاملة + verify.sh (بعد الموافقة).
3. اختبارا الناقل الحقيقي (يعملان تلقائياً في بيئة المشروع).
4. ترقية مفتاح الفهرس إلى (الاسم، الحجم، partial-hash-64KB) + علامات
   الشجرة البرمجية (v1.1 — موثقة في reconciliation).
5. استخلاص الوقود الكامل F1 (JSONL/Parquet/تقطيع) — خارج هذه الدفعة عمداً؛
   الموجود هو المخطط + القياس + صيغ الاستعلام فقط.
6. تنبيه: تعليق ترويسة `schema_v1_1_guard.sql` ما زال يقول إن قرار «ال»
   معلق — والقرار حُسم (الخيار أ، 2026-12-04 21:25). يُحدَّث التعليق
   في قاعدة المعرفة (ملف موثق، لم يُمس هنا).
7. مزامنة SortDriver/SmartMerge المحليين على Manjaro مع هذه الحمولة بعد
   دمجها (الوحدتان المحليتان لم تُدفعا إلى GitHub أصلاً).

## 7. تعديلات ملفات المستودع الموجودة (مواصفات تحرير — لم تُطبَّق)

### 7.1 `README.md` — أضف إلى جدول المحتويات بعد "Development Guide":
```markdown
- [Smart Sort & SmartMerge | الفرز الذكي والدمج](#smart-sort--smartmerge--الفرز-الذكي-والدمج)
- [AI Fuel | طبقة الوقود الذكي](#ai-fuel--طبقة-الوقود-الذكي)
```
وأضف قبل `## License | الترخيص`:
```markdown
## Smart Sort & SmartMerge | الفرز الذكي والدمج

محرك فرز موحد مشتق من أدلة دمج حقيقية (31 تقرير EXEC متحققاً: 21,603
صفوف — 21,235 فريدة / 356 تكراراً / 12 تعارضاً، 0 أخطاء).

- **المحرك القانوني**: `src/core/sort_engine.py` — تطبيع (فك URL-encoding،
  إزالة `_` بعد الامتداد)، قرار ثلاثي بالهاش (الفريد / التكرار / التعارض)،
  تصنيف بقواعد `src/core/sort_rules.yaml`، فهرس دائم JSON، أشجار مشاريع
  كاملة (memoQ/OCR/نسخ احتياطية)، سجل نقل JSONL + أمر تراجع.
- **SmartMerge**: `src/core/smart_merge.py` + `scripts/smart_merge.py` —
  دمج `sorted2` في `sorted` بنفس الدلالات: SHA-256، التكرار إلى
  `_Merge_Duplicates/` (لا يُحذف أبداً)، التعارض يحتفظ بالنسختين
  (لاحقة `_sorted2`)، حارس `--all` (`--confirm-all` + تنفيذ سابق ناجح).
- **CLI**: `python3 scripts/sort_drive.py --root <disk> inventory|plan|execute|undo`
  و`python3 scripts/smart_merge.py --root <disk> dry-run|merge` —
  dry-run افتراضي دائماً. التصميم الكامل: `docs/algorithm-v1.md`.
- **الربط**: `src/core/sort_engine_adapter.py` يوصّل المحرك بـ SafeMover
  الحقيقي (`on_conflict="reject"`) ويحوّل خططه إلى `DryRunPlan`
  لتنفيذ `RuleEngine.execute()`.

## AI Fuel | طبقة الوقود الذكي

الملفات المفرزة وقود لأدوات الذكاء الاصطناعي — طبقة مشتقة بجانب الأصول
(الأصول لا تُمس أبداً)، بمصدر وترخيص على كل سجل.

- `scripts/fuel.py init-db --db fuel.db` — قاعدة SQLite من مخطط v1 +
  تحصين v1.1 (المقيد لا يدخل فهرس العام أبداً).
- `scripts/fuel.py ocr-sample --input <pages|pdf> --output <dir>` —
  قياس CER/WER قبل الالتزام بأي محرك OCR (F7).
- `scripts/fuel.py query-forms <مصطلح>` — صيغ الاستعلام العربية لـ FTS5
  (الخيار أ: مع «ال» وبدونها). التصميم: `docs/fuel-schema-v1.md`.
```

### 7.2 `CHANGELOG.md` — أضف تحت `## [Unreleased]` مباشرة:
```markdown
### أُضيف — التطبيق الموحد v1 (محرك الفرز + SmartMerge + الوقود — 2026-12-05)
- **محرك الفرز الذكي v1** (`src/core/sort_engine.py` + `src/core/sort_rules.yaml`
  + `scripts/sort_drive.py`): تطبيع، قرار ثلاثي بالهاش، تصنيف بقواعد قابلة
  للتعديل، فهرس دائم، أشجار مشاريع كاملة، سجل نقل JSONL + `undo`؛
  89 اختباراً في حزمة v1 (87 تعمل هنا + 2 انحدار تتطلب ملفات الأدلة).
- **SmartMerge كميزة** (`src/core/smart_merge.py` + `scripts/smart_merge.py`):
  إعادة بناء نظيفة فوق المحرك (الوحدة الأصلية المحلية لم تُدفع إلى GitHub) —
  نفس الدلالات والحراس والتقارير.
- **المحوّل** (`src/core/sort_engine_adapter.py`): ربط SafeMover الحقيقي
  (تصحيح موثق: `success`/`checksum_after` لا `ok`/`sha256`) + تحويل الخطط
  إلى `DryRunPlan` لـ RuleEngine.
- **طبقة الوقود الخفيفة** (`src/fuel/` + `scripts/fuel.py`): مخطط SQLite v1
  + تحصين v1.1، قياس OCR على عيّنة، صيغ استعلام FTS العربية.
- **توثيق**: `docs/algorithm-v1.md`، `docs/fuel-schema-v1.md`،
  `docs/sort-rules-reconciliation.md` (خريطة ملفات القواعد الثلاثة + تتبع
  كل بند من `ifm_sort_rules_v1.yaml`).
```

## 8. خطوات الرفع بعد موافقة المستخدم (للوكيل الرئيسي)

```bash
cd ~/workspace/intelli-file-manager-app/repo
git checkout main && git pull origin main   # الأساس المتحقق: e4da2cb9
git checkout -b feat/unified-app-v1
# 1) انسخ الحمولة:
cp -r ../staging/src/core/sort_engine.py ../staging/src/core/sort_rules.yaml \
      ../staging/src/core/sort_engine_adapter.py ../staging/src/core/smart_merge.py src/core/
cp -r ../staging/src/fuel src/
cp ../staging/scripts/sort_drive.py ../staging/scripts/smart_merge.py ../staging/scripts/fuel.py scripts/
cp ../staging/tests/test_sort_engine.py tests/
cp ../staging/tests/unit/test_sort_engine_adapter.py ../staging/tests/unit/test_smart_merge.py \
   ../staging/tests/unit/test_fuel_cli.py tests/unit/
cp ../staging/docs/algorithm-v1.md ../staging/docs/fuel-schema-v1.md \
   ../staging/docs/sort-rules-reconciliation.md docs/
#    (أو: git apply ../patches/*.patch بالترتيب — متحقق: الـ19 تمر git apply --check)
# 2) طبّق تعديلي README وCHANGELOG من §7.
# 3) ./scripts/verify.sh && python3 -m pytest tests/unit -q
#    (البوابة: 0 خروج؛ أي فشل → توقف ولا تلتزم — قاعدة صفرية 3 في AGENTS.md)
# 4) git add -A && git commit -m "feat(sort): unified smart sort engine v1 + SmartMerge + AI-fuel CLI"
# 5) git push -u origin feat/unified-app-v1   ← قد يفشل 403 (تطبيق Muse بلا
#    صلاحية Contents:write — كما حدث في omni-medical-suite)؛ عندها يدفع
#    المالك الفرع نفسه ويفتح PR مسودة.
```

## 9. ملفات التسليم

- `staging/` — الحمولة الكاملة (تعكس مسارات المستودع).
- `patches/` — 19 باتشاً (5,010 أسطر)، كل ملف جديد باتش مستقل،
  متحقق بـ `git apply --check` على شجرة فارغة.
- `repo/` — المستنسخة على main `e4da2cb9`، بلا أي تعديل.
- هذا التقرير: `BUILD-REPORT.md`.
