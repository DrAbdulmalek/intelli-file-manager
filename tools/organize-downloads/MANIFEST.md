# خريطة التصنيف — من حقائق جلستك المعروضة فقط

> لست أرى محتويات جهازك؛ هذه القواعد مبنية على ما ظهر في جلسة Gemini CLI
> (22 مشروعًا، 76 عنصرًا في Downloads، وأسماء الملفات التي ظهرت صراحة قبل
> الانقطاع). ما لم يطابق قاعدة يذهب إلى `_unsorted` لتراجعه بنفسك — لا يُحذف
> ولا يُخمَّن.

## الملفات المذكورة صراحة في الجلسة → وجهتها المتوقعة
| الملف في Downloads | الوجهة | السبب من الجلسة |
|---|---|---|
| `7_box_editor_server.py` و`(1)` | arabic-handwriting-ocr-toolkit / (1)←_duplicates | المقارنة ظهرت بينها وبين نسخة المستودع الأحدث (27KB مقابل 19KB/17KB) |
| `01_segment_lines_deskew.py` (303 سطرًا) | arabic-handwriting-ocr-toolkit | نفس عائلة سكربتات التقطيع في الأدوات؛ قارن مع نسخة المستودع قبل الاعتماد |
| `winix_progress.py` (404 أسطر) | wine-ecosystem-watch | winix = أدوات Wine |
| `session-handoff.md` و`*.docx` تقارير | _research | Gemini بدأ «نقل سجلات جلسات AI ووثائق القرارات» قبل الانقطاع |
| `project_context.txt` (الضخم المكرر) | _research | وصفته الجلسة ملفًا مكررًا يحتاج أتمتة تحديث |
| `task02c-combined-against-06e9a1d.patch` | _research/patches | رقعة عمل سابقة — توثيق لا تشغيل |
| مكررات `repo_sync.py`/`discover_and_stage.py` إن وُجدت | _unsorted | أدوات إدارة المجلد نفسه — قرارك أنت |

## قواعد عامة (الأول المطابق يفوز)
| النمط في الاسم | الوجهة |
|---|---|
| box_editor, segment_lines, deskew, transcriber, trocr, paddle, ocr, handwrit, crop, synthetic | arabic-handwriting-ocr-toolkit |
| winix, wine | wine-ecosystem-watch |
| manjaro, pkgbuild | manjaro-doctor |
| dicom, faris | Faris-DICOM-Studio |
| telegram, tg_ | telegram-tools |
| dict, قاموس, med_name | dictionaries-csv |
| intelli, file_manager | intelli-file-manager |
| omni, prescription, وصفة, gradio | omni-medical-suite |
| radiology, dataset_registry | radiology-dataset-registry |
| correction_package, p0/p1 | correction-package |
| session_handoff, worklog, decision, تقرير, report, .docx, .md | _research |
| .patch, .diff, .bundle | _research/patches |
| ما لا يطابق شيئًا | _unsorted |

## إجراء المراجعة بعد التنفيذ (15 دقيقة تقريبًا)
1. `_duplicates/` — قارن بصمات SHA المذكورة في الخطة؛ احذف يدويًا بعد الاطمئنان
   (السكربت لا يحذف أبدًا؛ `--purge-duplicates` يعرض القائمة فقط).
2. `_unsorted/` — صنّف يدويًا أو أضف قاعدة جديدة في `RULES` داخل السكربت ثم
   أعد التشغيل (المكرر يتجاهل ما نُقل فعلًا).
3. `_research/` — إن كان اسم مجلد القرارات الذي أنشأته Gemini قبل الانقطاع
   مختلفًا (مثل `research-decisions`)، غيّر قيمة `RESEARCH` أعلى السكربت وستلتقط
   الجولات القادمة الوجهة الجديدة.
4. الملفات المنقولة داخل المشاريع = ملفات عابرة (untracked) — راجعها بـ
   `git status` في كل مشروع قبل أي commit، فالسكربت لا يعرف تاريخ git.
