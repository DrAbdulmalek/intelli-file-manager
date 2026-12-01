# نواة intelli-file-manager — مستخرجة من محادثة Gemini (2026-12-01)

> ⚠️ كود مرجعي غير مُختبَر (تحقق صياغي فقط) — شغّل الاختبارات قبل أي استخدام.
> القرار المعتمد في المحادثة: **منظّم ملفات عام آمن**، لا أداة متخصصة بالطب/OCR —
> التخصص يبقى في مستودعاته، وقواعد إضافية تُضاف لاحقًا فوق هذه النواة.

## الملفات
| الملف | الدور |
|---|---|
| `core.py` | `plan_organization` (خطة نقل بالتصنيف + كشف تكرار SHA-256) و`apply_plan` (dry-run/تنفيذ + journal JSONL) و`resolve_safe_path` (منع الخروج عن الجذر fail-closed) |
| `cli.py` | واجهة أوامر: `--dir` + `--dry-run` (افتراضي) / `--apply` / `--undo` (تراجع من السجل) / `--json` / `--no-dedup` |
| `test_intelli_file_manager.py` | اختبارات: منع اجتياز المسارات والروابط الرمزية، التكرار، منع الكتابة فوق الموجود، أمان التراجع ورفض السجل المخترق |
| `.github/workflows/tests.yml` | CI يشغّل unittest على كل push/PR |

## التشغيل
```bash
python3 cli.py --dir /path/to/test_folder --dry-run     # معاينة آمنة
python3 cli.py --dir /path/to/test_folder --apply       # تنفيذ فعلي + سجل
python3 cli.py --dir /path/to/test_folder --dry-run --json
python3 cli.py --dir /path/to/test_folder --undo --dry-run   # معاينة التراجع
python3 cli.py --dir /path/to/test_folder --undo --apply     # إرجاع فعلي
python3 -m unittest test_intelli_file_manager.py -v
```

## خطوات تجهيز المستودع (المعتمدة في المحادثة)
1. **أمنيًا أولًا**: افحص الكود وسجل `git log` عن توكنات/مفاتيح/ملفات `.env`
   قبل أي رفع.
2. **بنية واضحة**: `src/intelli_file_manager/` مع `core.py` و`cli.py` +
   `pyproject.toml`/`requirements.txt` بالاعتماديات الفعلية فقط.
3. **جاهزية محددة**: يُعد المستودع جاهزًا عندما يرتّب مجلدًا تجريبيًا في
   `dry_run=True` ثم ينفّذ ويكتب journal دون أخطاء مسارات أو كتابة عشوائية.
   (الاختبارات المرفقة تغطي هذه المعايير — مرّرها أولًا.)
