# تكافؤ مستهلك OCR — intelli-file-manager ‏(G0–G7، بلا G8)

التاريخ: 2026-12-25. البوابة: `ocr-core/docs/consumer-equivalence-gate.md`.
عينات اصطناعية/عامة فقط؛ لا بيانات خاصة، لا خدمة خارجية، لا حذف (G8 قرار مالك).

## الأرقام أولاً

| البند | القيمة |
|---|---|
| intelli-file-manager main | `8f65e1bad355b7e3e4333d6260d185f9c9cdd49d` (PR #126 مدموج، pin ‏`a2a3082`) |
| ocr-core main الحالي | `69a61ac08dc2c45ecd1dda24182949b6b5a58e15` |
| وحدات ocr-core التي يستخدمها intelli والمتطابقة بايتياً بين `a2a3082` و`69a61ac` | 7/7 |
| عينات اصطناعية في الحزام | 6 (5 صور + 1 PDF ممسوح بلا طبقة نص) |
| اختبارات مقاييس الحزام النقية | 5/5 ناجحة محلياً + `--self-test` |
| قياس G2–G6 بمحركات حقيقية | **لم يُشغَّل بعد** (الأسباب أدناه) |
| فشل سابق في main (خط أساس، لا علاقة له بهذا العمل) | 23 فشلاً في المجموعة الكاملة بأسماء مطابقة؛ unit ‏865 ناجحاً + 1 متخطى |

## حالة البوابات

| البوابة | الحالة | الدليل |
|---|---|---|
| G0 تسجيل المسار القديم | ✅ موثق ساكناً | `_legacy_pytesseract`: ‏pytesseract ‏`ara+eng`، بلا إعداد psm (افتراضي tesseract)، بلا ثقة، `ocr_engine="tesseract(legacy)"`، نص فارغ/غياب pytesseract ⇒ `ocr_success=False` بلا مفتاح خطأ، استثناء آخر ⇒ `ocr_error` |
| G1 تثبيت commit تحت الاختبار | ✅ | pin الحالي `a2a3082b0d644d6de827fcc449aac793508060e0` في `requirements-ocr-core.txt` و`setup.py`؛ الحزام يقبل `--ocr-core-sha` صريحاً |
| G2 تشغيل القديم/الجديد على العينات نفسها | ⏳ حزام جاهز، قياس معلّق | `scripts/ocr_equivalence_harness.py --run` |
| G3 ‏CER/WER ‏L1 + مقاطع حرجة + ترتيب قراءة | ⏳ مقاييس مختبرة 5/5، أرقام معلّقة | L1 لا يوحّد ة/ه ولا ي/ى ولا الأرقام الشرقية/الغربية |
| G4 مقارنة الأخطاء الحرجة حالةً حالة | ⏳ | الحزام يخرج `missing/extra` لكل عينة/مسار |
| G5 زمن/ذاكرة على عتاد المالك | ⏳ بتعريف البوابة: Manjaro المالك، لا VM | الحزام يقيس وسيط الزمن ودلتا ذروة RSS |
| G6 إثبات التراجع عند غياب core/engine/deps | ⏳ مسابر جاهزة، تشغيل معلّق | 4 مسابر subprocess: غياب ocr_core / pytesseract / كل تبعيات بايثون / ثنائي tesseract |
| G7 تقرير مجمّع في مستودع المستهلك | ✅ هذا الملف (مؤقت حتى أرقام G2–G6) | — |
| G8 حذف المكرر | 🚫 لم يُلمس | قرار مالك بعد نجاح G2–G7 |

### لماذا لم يُشغَّل القياس هنا

بيئة القياس المتاحة (VM) بلا أي محرك حقيقي: ثنائي `tesseract` غائب،
و`pytesseract` و`paddleocr` و`pymupdf` غير مثبتة (تم التحقق). تشغيل الحزام
هنا كان سيقيس فشلاً رشيقاً في المسارين فقط، لا تكافؤ دقة. إضافة إلى ذلك
تشغيل كود المستودعين محلياً يحتاج موافقة مالك صريحة بعد تنبيه أمان التنفيذ.
القياس الصحيح: على Manjaro المالك حيث المحركات مثبتة (وهو شرط G5 أصلاً):

```bash
python3 scripts/ocr_equivalence_harness.py --generate /tmp/ocr-equiv-samples
python3 scripts/ocr_equivalence_harness.py --run --samples /tmp/ocr-equiv-samples \
  --intelli-sha 8f65e1bad355b7e3e4333d6260d185f9c9cdd49d \
  --ocr-core-sha a2a3082b0d644d6de827fcc449aac793508060e0 \
  --out-json /tmp/ocr-equiv-report.json --out-md /tmp/ocr-equiv-report.md
```

## فروق سلوكية موثقة ساكناً (قبل أي قياس)

1. **المحرك يتبدل بالتصميم**: القديم tesseract فقط؛ الجديد paddle (`ar`)
   أولاً ثم tesseract (`ara+eng`, ‏`--psm 6` من ocr-core مقابل psm الافتراضي
   في القديم). النصوص ستختلف؛ التكافؤ يُحكم بـCER/WER والمقاطع الحرجة،
   لا بتطابق النص.
2. **الثقة**: القديم لا يعيد `ocr_confidence` أصلاً؛ الجديد يعيد ثقة paddle
   الحقيقية أو `0.0` (= غير معروفة) من tesseract — لا اختراع.
3. **الأخطاء**: الجديد يحفظ `paddle_error`/`tesseract_error` حتى عند نجاح
   اللاحق؛ القديم صامت عند غياب pytesseract/النص الفارغ.
4. **فجوة G6**: إن وُجدت محركات ocr-core لكنها كلها غير متاحة/فاشلة،
   `ocr_image` **لا يتراجع** إلى `_legacy_pytesseract` (التراجع فقط عند
   قائمة محركات فارغة). عملياً legacy يحتاج الثنائي نفسه، لكن العقد
   يختلف: تثبيت فيه pytesseract+الثنائي وocr-core مكسور جزئياً قد يفشل
   حيث كان القديم ينجح. قرار إصلاح قبل G8.
5. **الميتاداتا/المصدر**: `OCRResult.meta` (‏lang/psm/dpi/أسطر paddle) و
   `processing_time` و`pages` تُسقَط في عقد intelli؛ لا provenance لكل
   مستند في `ocr_service` (المستهلكون: `multimodal_processor` ينقل مفاتيح
   محددة، `classifier` يأخذ النص، `enhanced_multimodal` الثقة/المحرك).
6. **PDF**: intelli لا يملك OCR لملفات PDF — مسارات PDF الحالية استخراج
   طبقة نص فقط (`_extract_pdf_text` وأشباهه). ‏`process_pdf` في ocr-core
   يحتاج PyMuPDF ‏(AGPL-3.0) المتعارض مع قاعدة هذا المستودع (MIT، تجنّب
   PyMuPDF). عينة `pdf_scanned_image` في الحزام توثق هذا الفشل صراحة في
   المسارين بدل إخفائه.
7. **تحسين الصورة**: الجديد يفضل `enhance_for_ocr` من ocr-core عند توفر
   extra ‏`[preprocess]`، وإلا أساسيات PIL السابقة حرفياً.

## رفع الـpin ‏`a2a3082` ← `69a61ac`؟

الوحدات السبع التي يستخدمها intelli فعلاً متطابقة بايتياً بين الالتزامين
(تم التحقق ببصمات blob عبر GitHub): `engines/registry.py`،
`engines/tesseract.py`، `engines/paddle.py`، `engines/base.py`،
`postprocess/corrections_ar.py`، `postprocess/normalization.py`،
`preprocess/enhance.py`. التغيّر الوحيد المؤثر شكلياً `pyproject.toml`:
الإصدار 1.0.0 ← 1.1.0، إضافة `huggingface_hub` إلى extra ‏`jina` (لا يثبّته
intelli)، extra جديد `dictionaries`، إعداد ruff. أي أن الرفع **محايد سلوكياً**
لمسارات intelli الحالية، لكنه لا يغني عن قياس G2–G6 ولا يبرر G8.
التوصية: الرفع آمن متى قرره المالك (PR منفصل صغير يحدّث
`requirements-ocr-core.txt` و`setup.py` واختبار الـpin معاً)، أو البقاء على
`a2a3082` حتى قياس التكافؤ — لا فرق سلوكياً بين الخيارين اليوم.

## نقاط قرار للمالك

1. تشغيل قياس G2–G6 على Manjaro (الأمر أعلاه) أو تفويض تشغيله هنا بعد
   تثبيت tesseract/pytesseract — وبأي pin: `a2a3082` أم `69a61ac`؟
2. إصلاح فجوة G6 (تراجع legacy عند فشل كل محركات core) قبل أي G8؟
3. إضافة provenance (engine/lang/psm/زمن) إلى عقد `ocr_image`؟
4. PDF الممسوح: يبقى خارج OCR في intelli، أم مسار تصيير بلا PyMuPDF؟
5. عتبات قبول G3 من خط أساس مقاس (لا رقم عالمي) — تُحدد بعد أول قياس.
