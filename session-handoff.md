# Session Handoff — intelli-file-manager

**التاريخ**: 2026-11-29 21:15 UTC
**الفرع**: `main` @ `82e3e49`
**آخر وسم**: `post-merge-clean-state-2026-11-21`

## 📝 ملاحظة الجلسة

F006: شروط محتوى واعية (content_keywords مقابل document_text) + مسارات API للقواعد (dry-run/apply/undo-batch). 15 اختبارًا جديدًا؛ البوابة 797 passed, 1 skipped — صفر انحدار؛ ruff نظيف؛ verify.sh أخضر.

## 📊 حالة التحقق

| الفحص | النتيجة | المخرج |
|-------|---------|--------|
| pytest-unit | ✅ | `tests/unit/test_voice_controller.py ..........................           [100%]

===================` |

## 🔨 آخر الالتزامات

- `82e3e49 fix(mcp): keep file payloads out of feedback storage (#90)`
- `1077e5f chore(deps): update plotly requirement from >=5.18.0 to >=7.1.0 (#86)`
- `dc3020b chore(deps): update pytesseract requirement from >=0.3.10 to >=0.3.13 (#85)`
- `d4694c6 chore(deps): update ollama requirement from >=0.1.0 to >=0.6.3 (#84)`
- `f577a2c chore(deps): update watchdog requirement from >=3.0.0 to >=6.0.0 (#83)`

## ⚠️ تغييرات غير ملتزمة

```
M ROADMAP.md
 M feature_list.json
 M memory/decisions.md
 M progress.md
 D session-handoff.md
 M src/api/server.py
 M src/core/rule_engine.py
 M src/core/rule_schemas.py
?? tests/unit/test_content_aware_rules.py
```

## ➡️ الخطوة التالية

توحيد مستخرجات النص الأربع في وحدة واحدة (refactor)؛ ثم F004 بوابة منع الاستيراد المباشر لمحركات OCR.

---

*تم توليد هذا الملف بواسطة `scripts/session-handoff.py` — يُستبدل في كل جلسة؛ السجل الكامل في progress.md وMem0.*