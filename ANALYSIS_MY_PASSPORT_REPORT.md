# تقرير تحليل قرص My Passport — تكامل مع Intelli File Manager

## نظرة عامة

- **المسار:** `/run/media/xorthomson/My Passport/`
- **نوع القرص:** قرص خارجي (1.8T، NTFS/exFAT،mounted)
- **نقطة mount:** `/run/media/xorthomson/My Passport`
- **تاريخ الفحص:** 2026-12-02
- **حجم البيانات الإجمالي:** ~1.3T+

## هيكل المجلدات الرئيسية

| المجلد | الحجم التقريبي | المحتوى |
|--------|----------------|---------|
| `Lenovo laptop/` | 871G | نسخ احتياطية من لاب توب لينوفو، برامج، مستندات |
| `sorted/` | 311G | ملفات مرتبة سابقاً (تطبيقات، كتب، APK، إلخ) |
| `new/` | 76G | ملفات جديدة غير مرتبة |
| `مجلد جديد/` | 26G | ملفات متنوعة (PDF، صور، كnaitx OCR) |
| `samsung a12/` | 26G | نسخ احتياطية من هاتف Samsung A12 |
| `New Folder/` | 11G | مستودعات كود، مشاريع، ملفات ترجمة |
| `samsung sd card/` | 9.2G | بطاقة ذاكرة سامسونج |
| `Documents/` | 8.9G | مستندات، CSV، TXT، قوائم تكرار |
| `NewFolder/` | 8.4G | مستودعات كود، وثائق طبية، وسائط |
| `My memoQ projects/` | 2.2G | مشاريع ترجمة memoQ (XLF، DOCX) |
| `PROGRAMME MAJAR/` | 1.5G | برامج ऊर्जة (.NET Framework، Adobe Flash، إلخ) |
| `DuplicateCleanerPro/` | 520M | ملفات برنامج Duplicate Cleaner |
| `crops_backup_2026-11-24/` | 18M | نسخة احتياطية من قاعدة بيانات محاصيل (crops.db) |
| `نسخ احتياطية/` | 18M | نسخ احتياطية متنوعة |
| `Telegram Desktop/` | 3 ملفات | ملفات من سطح مكتب تيليجرام |
| `المجلدات النظامية` | — | `$RECYCLE.BIN`، `System Volume Information`، `.Trash-1000` |

## توزيع أنواع الملفات (الملفات المرئية في الجذر والمستويات القريبة)

| النوع | العدد | الوصف |
|-------|-------|-------|
| `.htm` | 12,931 | صفحات ويب محفوظة |
| `.html` | 1,480 | صفحات HTML |
| `.jpg` | 935 | صور |
| `.pdf` | 557 | مستندات PDF |
| `.txt` | 408 | ملفات نصية |
| `.pps` | 408 | عروض تقديمية |
| `.docx` | 357 | مستندات Word |
| `.log` | 313 | ملفات سجلات |
| `.xml` | 285 | ملفات XML |
| `.rar` | 272 | ملفات مضغوطة |
| `.doc` | 168 | مستندات Word قديمة |
| `.zip` | 96 | ملفات مضغوطة |
| `.csv` | 47 | ملفات بيانات جدولية |
| `.py` | 14 | سكريبتات بايثون |
| `.ini` | 9 | ملفات إعدادات |
| `.json` | — | ملفات إعدادات JSON |
| `.exe` | 16 | ملفات تنفيذية Windows |

## الملفات المفيدة لفرز الملفات الذكي (Intelli File Manager)

### 1. قائمة التكرارات (Duplicate Files)
- **المسار:** `Documents/1772025_duplicate_files_list.csv`
- **الحجم:** 167,015 سطر
- **المحتوى:** قائمة تكرارات من أداة Duplicate Cleaner تحتوي على:
  - أسماء الملفات، المسارات الأصلية، الأحجام، تواريخ الإنشاء والتعديل
  - أنواع الملفات، قيم التجزئة (Hash MD5)، أرقام المجموعات
  - يمكن استخدامها لتدريب وحدة `DuplicateDetector` في `src/core/duplicate_detector.py`
  - **ملاحظة:** حجم الملف كبير (>100MB)، لم يتم رفعه إلى GitHub (في `.gitignore`)

### 2. سكريبتات بايثون مفيدة
- **`scripts/disk_tools/generate_yaml.py`** — توليد ملفات YAML لـ Flatpak من قائمة حزم
- **`scripts/disk_tools/flatpak4all_yaml.py`** — بناء وتثبيت ملفات YAML لـ Flatpak
- **`scripts/disk_tools/deepseek_python_20250418_06fc9a.py`** — سكريبت بايثون (DeepSeek)
- **`scripts/disk_tools/deepseek_python_20250418_4929cd.py`** — سكريبت بايثون (DeepSeek)
- **`scripts/disk_tools/deepseek_bash_20250418_5a9bbf.sh`** — سكريبت Bash (DeepSeek)
- **`scripts/disk_tools/ocr_merger_gui.py`** — واجهة رسومية لدمج ملفات OCR
- **`scripts/disk_tools/merge_docx_files.py`** — دمج ملفات DOCX
- **`scripts/disk_tools/merge_alignment.py`** — محاذاة ودمج ملفات
- **`scripts/disk_tools/xlf-translator.py`** — مترجم ملفات XLF (memoQ)

### 3. ملفات إعدادات وتكوينات
- **`rules/disk_patterns/buildozer_settings.json`** — إعدادات Buildozer لـ Android
- **`rules/disk_patterns/hanga_settings.json`** — إعدادات إضافية
- **`rules/disk_patterns/config.ini`** — إعدادات kivy-designer

### 4. ملفات طبية وترجمة
- **`My memoQ projects/`** — مشاريع ترجمة تحتوي على ملفات XLF وDOCX (طبية)
- **`NewFolder/مستودعات_كود/`** — كود برمجي للمستودعات
- **`samsung a12/`** — مستندات طبية (DOCX) وصور

## التوصيات للتكامل مع Intelli File Manager

### أ. استخدام قائمة التكرارات (CSV)
يمكن استيراد `1772025_duplicate_files_list.csv` إلى وحدة `DuplicateDetector` في `src/core/duplicate_detector.py` لتحديد الملفات المكررة عبر قيم التجزئة (Hash) قبل نقلها أو أرشفتها.

### ب. توسيع safe_mover مع المنطق من القرص
السكريبتات في `scripts/disk_tools/` يمكن أن تُلهم تحسينات على `safe_mover` مثل:
- محاذاة الملفات قبل الدمج (merge_alignment.py)
- دمج ملفات DOCX متعددة (merge_docx_files.py)
- واجهة رسومية لدمج OCR (ocr_merger_gui.py)

### ج. حماية المسارات الحساسة
القرص يحتوي على ملفات حساسة يجب حظرها عبر `sensitive_barrier`:
- `*.env`، `*.key`، `*.pem` — ملفات مفاتيح وشهادات
- `Google Passwords.csv` — كلمات مرور
- `Activation Code.txt` — رموز تفعيل
- `Microsoft .NET Framework`، `Adobe Flash Player` — برامج قد تحتوي على مفاتيح ترخيص

### د. 확장规则 للفرز
يمكن إضافة أنماط جديدة إلى `rules/` بناءً على هيكل المجلدات في القرص:
- مجلدات طبية (مشاريع memoQ، مستندات samsung a12)
- مجلدات برمجية (مستودعات كود، kivy-designer)
- مجلدات الوسائط (صور، فيديو، صوت من samsung a12)

## ملفات تم رفعها إلى GitHub

| المسار في المستودع | المصدر | الوصف |
|-------------------|---------|-------|
| `scripts/disk_tools/generate_yaml.py` | `/run/media/xorthomson/My Passport/NewFolder/مستودعات_كود/generate_yaml.py` | توليد YAML لـ Flatpak |
| `scripts/disk_tools/flatpak4all_yaml.py` | `/run/media/xorthomson/My Passport/NewFolder/مستودعات_كود/flatpak4all_yaml.py` | بناء Flatpak YAML |
| `scripts/disk_tools/deepseek_python_20250418_06fc9a.py` | `/run/media/xorthomson/My Passport/sorted2/programmimg/` | سكريبت بايثون DeepSeek |
| `scripts/disk_tools/deepseek_python_20250418_4929cd.py` | `/run/media/xorthomson/My Passport/sorted2/programmimg/` | سكريبت بايثون DeepSeek |
| `scripts/disk_tools/deepseek_bash_20250418_5a9bbf.sh` | `/run/media/xorthomson/My Passport/sorted2/programmimg/` | سكريبت Bash DeepSeek |
| `scripts/disk_tools/ocr_merger_gui.py` | `/run/media/xorthomson/My Passport/sorted2/programmimg/` | واجهة دمج OCR |
| `scripts/disk_tools/merge_docx_files.py` | `/run/media/xorthomson/My Passport/New Folder/` | دمج ملفات DOCX |
| `scripts/disk_tools/xlf-translator.py` | `/run/media/xorthomson/My Passport/New Folder/` | مترجم XLF |
| `scripts/disk_tools/merge_alignment.py` | `/run/media/xorthomson/My Passport/Lenovo laptop/D/` | محاذاة ملفات |
| `rules/disk_patterns/buildozer_settings.json` | `/run/media/xorthomson/My Passport/sorted2/programmimg/kivy-designer/` | إعدادات Buildozer |
| `rules/disk_patterns/hanga_settings.json` | `/run/media/xorthomson/My Passport/sorted2/programmimg/kivy-designer/` | إعدادات إضافية |
| `rules/disk_patterns/config.ini` | `/run/media/xorthomson/My Passport/sorted2/programmimg/kivy-designer/` | إعدادات kivy-designer |
| `data/disk_duplicates/README.md` | أُنشأ محلياً | توثيق ملفات القرص |
| `data/disk_duplicates/1772025_duplicate_files_list.csv` | `/run/media/xorthomson/My Passport/Documents/` | **محلي فقط** (في .gitignore لحجمه الكبير) |

## ملاحظات الأمان

1. جميع الملفات المنقولة من القرص تُعامل كمواد مصدر غير موثوق بها حتى تُفحص عبر `sensitive_barrier` و `path_policy`
2. ملف `.env`، `*.key`، `*.pem`، `Google Passwords.csv` يجب حظرها تلقائياً
3. لا يتم معالجة أي ملفات خارج `tempfile.TemporaryDirectory()` في الاختبارات
4. ملف CSV التكرارات بحجم 167K سطر لم يُرفع إلى GitHub لأسباب تتعلق بالحجم (git-lfs غير متوفر)
