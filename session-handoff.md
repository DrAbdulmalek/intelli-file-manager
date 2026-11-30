# Session Handoff — intelli-file-manager

**التاريخ**: 2026-11-29 21:29 UTC
**الفرع**: `feat/content-aware-rules` @ `cbbad06`
**آخر وسم**: `stage-content-aware-rules-complete`

## 📝 ملاحظة الجلسة

F007: حواجز أمان موحدة (DRY_RUN/حد الدفعات/مسارات محمية بفلسفة جذور-ذاتية مقابل أشجار) + عقد خطأ موحد (IFMException → JSON عربي مع request_id) + .env.example. 23 اختبارًا جديدًا؛ البوابة 820 passed, 1 skipped — صفر انحدار؛ verify.sh أخضر.

## 📊 حالة التحقق

| الفحص | النتيجة | المخرج |
|-------|---------|--------|
| pytest-unit | ✅ | `tests/unit/test_voice_controller.py ..........................           [100%]

===================` |

## 🔨 آخر الالتزامات

- `cbbad06 feat(rules): شروط محتوى واعية (content_keywords) + مسارات API للقواعد`
- `82e3e49 fix(mcp): keep file payloads out of feedback storage (#90)`
- `1077e5f chore(deps): update plotly requirement from >=5.18.0 to >=7.1.0 (#86)`
- `dc3020b chore(deps): update pytesseract requirement from >=0.3.10 to >=0.3.13 (#85)`
- `d4694c6 chore(deps): update ollama requirement from >=0.1.0 to >=0.6.3 (#84)`

## ⚠️ تغييرات غير ملتزمة

```
M ROADMAP.md
 M feature_list.json
 M memory/decisions.md
 M progress.md
 D session-handoff.md
 M src/api/server.py
?? src/core/exceptions.py
?? src/core/safety_guards.py
?? tests/unit/test_safety_guards.py
```

## ➡️ الخطوة التالية

دمج المالك للـ PRين المتراكمين؛ ثم كاش التجزئة/النص (9.3) أو توحيد مستخرجات النص — جلسة مستقلة.

---

*تم توليد هذا الملف بواسطة `scripts/session-handoff.py` — يُستبدل في كل جلسة؛ السجل الكامل في progress.md وMem0.*