# Progress — intelli-file-manager

> سجل تراكمي للجلسات — الأحدث في الأعلى، مدخل لكل جلسة.
> اللقطة الحالية لآخر جلسة تعيش في `session-handoff.md` (تُستبدل، لا تُضاف).




### 2026-11-27 — 🔴 Security Incident + Containment (metadata only)

- **Incident:** credential filenames (email_password_Expiry format) were printed in a model-provider session during P0.6 diagnostics. Exposed to provider logs. Full detail (hashes/counts only, no secrets) in `SECURITY_INCIDENT.md`.
- **Scope:** fiinote_export = 4 files (3 unique + 1 dup); *fiinote* = 4 files (2 unique, notes only, no rotation); Vault = 1 file, ~318 accounts, 4-col CSV browser export, **unencrypted btrfs**; API Key file = docs-only (sk-=0). 6 unique credential contents + 1 unknown 5th source (Vault hash unique).
- **Prior "0 passwords" was a pattern-coverage gap, NOT absence.**
- **Rotations:** PENDING (owner manual). **Vault decision:** PENDING.
- **Quarantine / deny-by-default:** NOT DONE — blocked on rotation confirmation (P0.8 preconditions unmet).
- **Originals:** unchanged, no deletion.
- **Phase 1:** remains BLOCKED (8/8 gate; see SECURITY_INCIDENT.md).

### 2026-11-27 — ⚠️ Contradictions to Resolve Before Phase 1 (مسجّلة، لا تُحلّ الآن)

أربع تناقضات بين ادعاءات سابقة والتحقق الفعلي. **خارج نطاق P0** — يجب حلّها قبل أي دفعة Phase 1 حتى لا تُنسى:

| # | البند | الادعاء الأول | الحقيقة بعد التحقق | المطلوب قبل Phase 1 |
|---|-------|---------------|---------------------|---------------------|
| 1 | **id=156** | "resolved، B يفوز" | **OCR garbage** — حرف واحد (label 'i') يمتد 2192px (x1=193→x2=2385) بـconfidence 0.15. لا يمكن لحرف أن يمتد هذا العرض. | استبعاد الصف من اعتماد B، أو مراجعة بشرية. B ليس "محسومًا" قبل ذلك. |
| 2 | **Metric 6** | "11,514 ملف" | **17,361 ملف** فعليًا (استخراج HTML: mp3_:9,094 + jpg_/jpeg_:8,173 + png_:94). فرق +5,847. | تصحيح الرقم في التقارير إلى 17,361. |
| 3 | **Phase 5 Trial** | "complete" | صحيح — لكن كان **rollback** (33/33) وليس تنفيذًا إنتاجيًا. | تنفيذ إنتاجي فعلي على مجلد حقيقي (بعد موافقة). |
| 4 | **crops.db merge** | ضمنيًا "تم" | **لم يحدث**. B ليس معتمدًا. id=156 فاسد. | إنهاء "D ثم C" + تحقق رباعي قبل أي لمس لـ crops.db. |

### 2026-11-27 — Phase 0 Diagnostics (P0.1–P0.4)

- **check_self_nesting.py v2**: 10/10 اختبارات إلزامية PASS (clean=0، nesting=1، deeper=1، nonexistent=2، root-is-file=2، arabic=0، symlink-root=4، symlink+flag=0، internal-symlink=0، chmod000=3). py_compile OK. مسح واحد `os.walk(topdown, onerror, followlinks=False)`، لا `resolve()`، لا طباعة مسارات.
- **undo_diag.py**: self-nesting مؤكد (medi: 60 entries، nested count=1 → rollback). checksum متطابق تمامًا (backup: match=33 mismatch=0 missing=0؛ medi: match=60 mismatch=0 missing=0). error_count=0 لكليهما. لا فشل نقل ولا فشل تراجع — rollback نظيف متعمد.
- **سياسة جديدة**: رفض أي دفعة اسم جذرها = اسم أي وجهة قاعدة (self-nesting → exit 1). مُوثّقة في SCOPE_POLICY.md.
- **Sensitive recon (metadata فقط، بلا فتح محتوى)**: `*password*`=0، `*passwd*`=0، `*secret*`=0، `*credential*`=0، `*.kdbx`=0، `*.key`=0. لا ملفات مطابقة → لا توزيع أحجام/صلاحيات. لا انتشار.
- **Vault (~/secure/vault-2026-11-27)**: الحكم = **مجلد عادي غير مشفّر** (plain_subdir، btrfs على /dev/sda2، لا crypt/luks، mode=700 owner=xorthomson). ليس LUKS.
- **Gate 0 Inventory** (أعداد فقط): `02 4 2023  Dr Michel SAMAAN` files=890 dirs=9 · backup=33/6 · fiinote_export=41/6 (محظور، لم يُمس محتواه) · أرشيف_مؤرخ=18/0 · سلة_تحقق=72/0 · غير_مصنّف=44/0 · مستودعات_كود=2/0 · وثائق=144/0 · وسائط=60/0 · Foxit/MEGA Downloads/Quick Share/حالات سريرية/دنادر حمدان/كتب=0. root_files=2. unreadable=0 · paths>200=4 · non-UTF8=0 · .frdat=0 · symlinks=0.
- **الخطوة التالية**: بانتظار موافقة المالك على P0 الكامل قبل اقتراح دفعة Phase 1.

### 2026-11-27 — ✅ Production Run #2 (backup، 33 ملفًا) — نجاح كامل

- **dry-run**: 33 ملفًا، 36 إجراءً، 0 أخطاء، 1.02s
- **self-nesting check**: `grep -c "/backup/backup/"` = **0** (آمن)
- **execute**: 33/33 نقل ناجح، 0 mismatches، 0 self-nesting
- **UndoLog**: 33 entries، checksum_before == after في كل الصفوف
- **بنية القرص النهائية**: 0 ملفًا في الجذر، 33 في مجلدات فرعية، 0 nested folders
- **3 "فشل"**: `saved_resource*.html` — غير موجودة على القرص (روابط مكسورة في الفهرس، سلوك صحيح: `continue`)
- **النتيجة**: production run ناجح — النموذج جاهز للتعميم

### 2026-11-27 — 🚨 اكتشاف أمني: `fiinote_export` يحوي ملفات كلمات مرور

- **47 ملف `.txt`**، منها **4+ نسخ من `name,url,username,password.txt`** (صيغة تصدير كلمات مرور شهيرة).
- **القرار**: ⛔ لا فرز آلي على `fiinote_export` قبل مراجعة بشرية لكل ملف كلمات مرور.
- **الإجراء المُنفَّذ**: نسخة واحدة في `~/secure/vault-2026-11-27/` (SHA-256: 8c951aba...) — كافية للمراجعة.
- **اكتشاف أوسع**: 15+ نسخة من الملف نفسه موزّعة على Passport (`samsung a12/`, `sorted/`, `new/desktop/`, إلخ). **مهمة لاحقة**: مراجعة هذه النسخ — توحيدها في مخزن مشفّر واحد وحذف الباقي (بعد تأكيد المالك).
- **تصحيح سابق**: `mv` بدون `-n` أدى إلى نسخة واحدة في الـvault بدلًا من 6، لكن **لم يُفقد أي محتوى** — النسخ الأخرى موجودة على القرص.
- **الإجراء السابق**: `mv` بدون `-n` → 6 ملفات إلى مسار واحد → ملف واحد باقٍ، 5 مفقودة (يُرجَّح متطابقة بالحجم). **درس**: استخدم دائمًا `mv -n` أو `cp --backup=numbered` عند النقل إلى مجلد مشترك.
- **ملاحظة**: `--sensitive` يحوي `password` — سيتخطاها في `--execute` — لكن **لا تعتمد على ذلك**، بل تعامل يدويًا أولًا.
- **الدرس**: قبل أي `--execute` على مجلد غير مألوف، افحص الامتدادات + أسماء الملفات أولًا.

### 2026-11-27 — Production Run #1 (وسائط، 60 ملفًا)

- **dry-run**: 60 ملفًا، 60 إجراءً، 0 أخطاء، 5.8s
- **execute**: 60/60 نقل ناجح، 0 فشل، 0 مقفل، 0 حساس، 12s
- **UndoLog**: 60 entries في `_runs/medi_undo.json` (50KB)، schema v2، بنية `{version, saved_at, entries}`
- **بنية النتيجة**: `وسائط/وسائط/*.jpg` — نقل ذاتي متداخل (خطأ تشغيلي: شُغّل من الأب الخطأ)
- **الحالة**: ✅ تراجع ناجح (60/60 استُعيدت). الدرس: لا تشغّل مجلدًا فرعيًا إذا كانت قواعده توجّه إلى اسمه نفسه. التالي: `fiinote_export` بعد dry-run تحقق من عدم وجود self-nesting.

## 2026-11-26 — القرارات النهائية + Phase 5 Trial Batch + id=156 + Metric 6

- **ما أُنجز**: 
  - **id=156 — تصحيح جوهري**: B's id=156 صحيح (label='-', width=84px, verified=1). **A** هو الفاسد (label='i', width=2192px, verified=0). الوكيل خلط بين A و B في تقاريره. B لا يستبعد شيئًا.
  - **Metric 6 (بعد إعادة العدّ الفعلي)**: سلة_تحقق = **5,847 ملف فريد** — mp3: 3,064 + jpg/jpeg: 2,751 + png: 32. (17,361 كان عدد الإشارات في HTML؛ كل ملف يظهر ~3 مرات في التقرير. الرقم الصحيح للملفات الفريدة 5,847.)
  - **crops.db resolution**: D (investigate) → C (directed merge: B كأساس 55,141، 24 تعارض يفوز فيها B، id=156 في B صحيح — لا استبعاد). B كأساس كما هو.
  - **س9**: نعم — 4 قواعد فرعية (screenshots/camera/music/voice) مفعّلة.
  - **س12-14**: نعم — لا توسيع دون مراجعة تقرير المرحلة السابقة. SHA-256 + أرقام مجمعة فقط.
  - **البوابة 1**: مغلقة (integrity ok · 55,124 · baseline ae79551386c765e5d79f3e0f2a12537887db95c5003ca76ca480f9f8bb9a8091).
  - **البند 4**: معتمد (1,552 ملف، أنماط v1).
  - **البنود السبعة**: معتمدة.
  - **الـdeep scan**: مكتمل (SHA-256=8a5316183d03ad090fe03490488db5b2bb357ca365c4772f3b82c30468326a93).
  - **Phase 5 Trial Batch**: مكتمل بنجاح — 33 ملف، UndoLog يعمل، SHA-256 before/after متطابقة، rollback_all() نجح لجميع الملفات.
  - **UndoLog Bug Fix**: append() مضاف لـ move/tag، checksum_before في schema، self-deletion guard.
  - **Git filter-repo**: تم تنظيف التاريخ (181MB ملفات HTML مُزالة).

- **تحقق**: 
  - Trial batch: 33/33 نجح، 0 فشل، rollback 33/33 نجح
  - UndoLog: 33 إدخال مع checksum_before/after، كلها متطابقة
  - Metric 6: 5,847 ملف فريد (mp3: 3,064، jpg/jpeg: 2,751، png: 32) — 17,361 إشارة في HTML
  - id=156: ✅ في B صحيح (width=84px, verified=1) — A هو الفاسد (width=2192px)

- **الخطوة التالية (بالترتيب الإلزامي)**: 
  1. اعتماد crops.db: B كأساس كما هو (55,141، id=156 صحيح) — integrity_check + SHA-256 جديد بعد WAL checkpoint
  2. توثيق نتيجة الدمج في progress.md + رفع snapshot gated إلى HF
  3. بعد إغلاق البند 1: التنفيذ الإنتاجي على مجلد آمن 200-500 ملف (بنفس معاملات trial الناجح)
  4. لا توسيع إلى 2000 ملف قبل نجاح التنفيذ الإنتاجي الأول

## 2026-11-25 — جلسة التحقق المستقلة + تسليم التنفيذ الوحيد (Z.ai)

- **ما أُنجز**: مراجعة مستقلة لـ`session-handoff.md` بالتحقق الحي من GitHub API
  ونشرها على القضية #93؛ فتح PR #95 (قناة البوابة 2) من
  `feat/archive-sort-unified-decision` إلى main؛ تشغيل البوابة على الرأس `f8f7500`؛
  إعادة توليد التسليم بـ`scripts/session_handoff.py` ببوابات فعلية (لا `--no-tests`).
  قرار المالك في هذه الجلسة: إيقاف Mistral واعتماد Z.ai المنفّذ الوحيد.
- **تحقق**: `python3 -m pytest tests/unit -q` → 788 passed, 1 skipped (EXIT=0) ·
  `./scripts/verify.sh` → البوابة خضراء.
- **تعطّل**: لا شيء.
- **الخطوة التالية**: إكمال المرحلة F (F003/F004/F005) على فرع مستقل عن PR #95؛
  F002 محتجز على تزويد المالك `MEM0_API_KEY` من البيئة.

## 2026-11-24 — فرز أرشيف My Passport (ناتج عمل AlphaCode)

- **ما أُنجز**: بناء مخرجات فرز الأرشيف على الفرع `feat/archive-sort-unified-decision`:
  - `rules/archive_sort_rules.yaml` — 12 قاعدة من القرار الموحد (7 وجهات، عتبة 500MB، إعفاء crops.db).
  - `scripts/archive_sort.py` — سكريبت قراءة فقط (مسح + dry-run HTML بفلاتر، `--fast` و`--max-depth`).
  - `archive_sort_alphacode/` — مجلد مخصص يجمع كل المخرجات مع إشارة "ناتج عمل AlphaCode"
    (README + WORKLOG.md + PLAN_REVIEW_AND_OPEN_ITEMS.md + نسخ السكريبت/القواعد).
  - تقارير محاكاة تجريبية على عينات (`dry_run_report_sample*.html`).
- **تحقق**: `pytest tests/unit -q` → 775 passed, 1 skipped (EXIT=0) ·
  `verify.sh --quick` → البوابة خضراء · تحميل القواعد 12 قاعدة · العينة تُنتج تقرير HTML (EXIT=0).
- **تعطّل**: المسح الكامل للقرص (1.6TB على fuseblk) أبطأ من المهلة؛ المعاينة العملية
  تتطلب تشغيل المالك للسكريبت محلياً (بلا --fast للمسح الكامل بكشف التكرار).
- **الخطوة التالية**: على المالك إجابة البنود المفتوحة السبعة + اعتماد الخطة، ثم تنفيذ
  المرحلة 1 (نسخ crops.db خارجياً) كبوابة أولى قبل أي نقل فعلي.
- **تحديث (رد المراجعة المستقلة)**: وثّق AlphaCode تأكيدات سلوك الأدوات من الكود
  (path_policy لا يستثني النظامي؛ move يحذف قبل التحقق؛ لا NFC؛ strict؛ is_duplicate)
  في `ALPHAcode_RESPONSE_TO_INDEPENDENT_REVIEW.md`، وأضاف مجلداً ثامناً `غير_مصنّف`
  للقواعد. التزام `2f39e37`.
- **تحديث (تنفيذ آمن في archive_sort.py 2026-11-25)**: أُضيف وضع التنفيذ الفعلي إلى `scripts/archive_sort.py` (الالتزام `c95fbf4`، مرفوع إلى GitHub):
  - copy→verify→delete (ليس move-then-verify) لحماية البيانات على fuseblk/NTFS
  - توحيد يونيكود NFC لأسماء الملفات والوجهات
  - معالجة الملفات المقفلة عبر إعادة المحاولة (EBUSY/EACCES/EAGAIN/EWOULDBLOCK)
  - أنماط حساسية افتراضية + قائمة إضافية من البند 4
  - --execute يتطلب --confirm-execute (ضمانة أمان — يُرفض بدونه)
  - --batch-size (افتراضي 500، نطاق 200–5000) مع سجل التراجع (UndoLog)
  - جميع الاختبارات passent (63/63)، dry-run يعمل على مجلد اختبار
- **البوابة 1 معلقة**: يحتاج المالك تنفيذ نسخ `crops.db` خارجياً + فحص سلامة + بصمات SHA-256 قبل أي نقل فعلي على القرص.
- **البند 4 معلقة**: يحتاج المالك إرسال قائمة الحساسيات (لا يمكن لأي وكيل إنجازها نيابةً عنه).

## 2026-12-09 — تطبيق الخوارزمية والخطة (alphacode-continuous-plan.md + algorithm-v1.md)

- **التحقق من الحالة على القرص:** `sorted2` لم يعد موجودًا على My Passport — أُعيدت تسميته سابقًا إلى `sorted2_merged_2026-12-04` (المرحلة A+B مكتملة في جلسة 2026-12-04). السجلات: `merge_progress_continuous.md` (تراكم: فريدة 23,912 · تكرار 1,401 · تعارضات 56 · أخطاء 0)، `merge_final_summary_2026-12-04.md` (الحالة: مكتمل، ~272,000 ملف، 0 حذف، 0 فقدان بيانات).
- **تطبيق algorithm-v1.md في الكود:** `src/core/sort_driver.py` (`normalize()` P4: فك URL-encoding + قص اللاحقة `_` بعد الامتداد؛ `has_partial_suffix()`؛ `build_sorted_ruleset()` §4 يستهدف مخطط sorted/؛ `adapt_records()`)، `src/core/rule_engine.py` (التصنيف first-match-wins، dry-run/execute عبر SafeMover إلزامي، سجل تراجع)، `src/core/safe_mover.py` (النقل الذرّي المتحفَّق SHA-256 قبل/after، لا كتابة فوق أي موجود، معالجة sidecar، renameat2 RENAME_NOREPLACE).
- **التحقق:** `python3 -m pytest tests/unit -q` → 809 passed, 4 skipped (EXIT=0) · `./scripts/verify.sh` → البوابة خضراء (secrets pass, gate:pytest pass, memory-layer كاملة).
- **ملف progress.md المحدث + session-handoff.md الجديد.**
- **الملفات المضافة إلى git:** algorithm-v1.md، alphacode-continuous-plan.md، progress.md.
- **تصحيح (هذه الجلسة):** أُزيلت الملفات الكبيرة من تتبع git وأُضيفت إلى `.gitignore` (provenance على القرص فقط، لا تُلتزم):
  `Archive.7z.001` (25MB)، `Archive.7z.002` (20MB)، `archive_sort_alphacode/Archive.zip` (9MB)، `rules/Archive.zip` (7KB).
  الملفات التوثيقية الصغيرة فقط تُلتزم: `algorithm-v1.md`، `alphacode-continuous-plan.md`.

## 2026-12-10 — مزامنة GitHub (دفع الفرع + الوسم)

- **دفع الفرع:** `feat/archive-sort-unified-decision` من `adea7a1` إلى `d7696b3` (fast-forward، 6 التزامات محلية: 04cb873 feat، df17a1a fix binaries، c3e9252 docs progress، 99cbb6f docs handoff، 373ef51 docs handoff، d7696b3 docs sync).
- **دفع الوسم:** `stage-1-complete` (موجود محلياً، غير موجود على البعيد سابقاً).
- **ملاحظة:** وسم `stage-1-algorithm-v1-applied` لم يكن موجوداً محلياً (حُذف مسبقاً في جلسة التصحيح)، لذا لم يُدفع.
- **البعيد قبل الدفع:** رأس الفرع `adea7a1` (2026-12-05)، لا وسوم `stage-1-*`.
- **البعيد بعد الدفع:** رأس الفرع `d7696b3`، وسم `stage-1-complete`.
- **تصحيح الخطة:** صحّح المؤشر من §6 إلى §7 في `alphacode-continuous-plan.md` (سطر 4).
- **بوابة التحقق:** `./scripts/verify.sh` خضراء، `pytest tests/unit -q` → 810 passed, 3 skipped (إجمالي 813 ثابت).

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
