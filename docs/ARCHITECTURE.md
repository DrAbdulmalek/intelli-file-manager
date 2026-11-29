# ARCHITECTURE — البنية المعمارية لـ IntelliFile Manager

> وثيقة الإحالة للمطور/الوكيل الجديد. تشرح الشكل الفعلي للكود على `main` —
> لا المخططات المرغوبة. القرارات الجوهرية موثقة كـ ADRs في [docs/adr/](adr/).
> فجوات التطوير القادمة موثقة في [docs/DELTA_SPEC.md](DELTA_SPEC.md).

## النمط العام

تطبيق سطح مكتب **Local-first** (ADR-0002) بثلاث واجهات فوق نواة واحدة:

```mermaid
flowchart LR
    subgraph واجهات
        DESKTOP[PySide6<br/>src/desktop + src/gui]
        WEB[Next.js<br/>web/]
        MCP[MCP Server<br/>src/mcp_server]
    end
    subgraph طبقة الـAPI
        API[FastAPI<br/>src/api/server.py]
    end
    subgraph النواة src/core
        BARRIER[sensitive_barrier<br/>الحاجز أولاً — ADR-0004]
        INVENTORY[file_inventory<br/>مسح + SHA-256]
        RULES[rule_engine + rule_schemas<br/>YAML، first-match]
        AI[ai_engine<br/>اقتراحات خلف الحاجز]
        DUP[duplicate_detector<br/>SHA-256 + تشابه دلالي]
        MOVER[SafeMover<br/>لا overwrite — ADR-0001]
        UNDO[UndoLog + ActionLog]
        PREF[preference_engine + preference_store]
        OCR[ocr_service + metadata_extractor]
    end
    subgraph الذكاء المحلي
        OLLAMA[Ollama<br/>src/ai/classifier.py]
    end
    DESKTOP --> API
    WEB --> API
    MCP --> API
    API --> BARRIER
    BARRIER --> INVENTORY
    INVENTORY --> RULES
    INVENTORY --> AI
    AI --> OLLAMA
    INVENTORY --> OCR
    INVENTORY --> DUP
    RULES --> MOVER
    MOVER --> UNDO
```

## التدفق الملزم لكل عملية ملفات (البوابة 8)

```
مسح (file_inventory) → حاجز الحساسية (is_sensitive_path قبل أي قراءة محتوى)
→ dry-run (rule_engine.dry_run / dry_run_reporter) → مراجعة بشرية
(لوحة preview أو /api/rules/apply مع approved_files)
→ تنفيذ (SafeMover: لاحقة عند التضارب، لا overwrite مطلقاً)
→ تسجيل (UndoLog بعقد الاسترداد + ActionLog)
→ تراجع (/api/rules/undo-batch أو rollback_last)
```

لا يوجد مسار تنفيذ يمنع المراجعة. الحذف النهائي غير موجود أصلاً — `delete_flag` وسم فقط (ADR-0005).

## البنية الفعلية

| المجلد | الدور |
|---|---|
| `src/core/` | النواة: inventory، barrier، rule engine (schemas+engine)، ai_engine، duplicate_detector، ocr_service، metadata_extractor، file_handler، safe_mover، undo_log، action_log، medical_db، preference_engine/store، watcher، dry_run_reporter، classifier_preferences |
| `src/api/` | FastAPI (`server.py`): نقاط القواعد (dry-run/apply/undo-batch)، التكرارات (scan/preview-deletion/export-csv)، Copilot RAG، القصاصات التدريبية |
| `src/ai/` | `classifier.py` — عميل Ollama (httpx → localhost:11434، فحص `/api/tags`، رسائل تدهور عربية، وضع LIGHTWEIGHT) |
| `src/db/` | `snippet_db.py` (قصاصات OCR)، `medical_db.py` (وضع طبي)، `chroma_db.py` (متجهات)، `observability.py` |
| `src/desktop/` | تطبيق PySide6: `app.py`, `main_window.py`, `settings.py`, `crash_recovery.py`, `keyboard_shortcuts.py`, `controllers/`, `panels/` (inventory/preview/action_log/preferences) |
| `src/gui/` | عناصر واجهة إضافية (نافذة رئيسية بديلة + components) |
| `src/mcp_server/` | خادم MCP للوكلاء الخارجيون — بنفس حواجز النواة |
| `src/integrations/`, `src/services/`, `src/plugins/`, `src/ui/`, `src/utils/` | تكاملات، خدمات، نظام إضافي، واجهات مساعدة |
| `web/` | واجهة Next.js (لوحة الويب) |
| `docs/` | التوثيق: هذا الملف، DELTA_SPEC، ADRs، SENSITIVE_BARRIER، MEDICAL_DB، HARNESS، سجلات المراجعات المستقلة |
| `tests/` | unit (831 اختباراً محمَّلاً محلياً) + integration + benchmarks + KNOWN_FAILURES.md |
| `scripts/` | أدوات التشغيل (`verify.sh` بوابة الجلسة، session_handoff، …) |

## المخازن (ADR-0003: لا ORM)

| المخزن | النمط | الوظيفة |
|---|---|---|
| `src/db/medical_db.py` | SQLite stdlib | الوضع الطبي (سجلات مجهّلة) |
| `src/db/snippet_db.py` | SQLite stdlib | قصاصات OCR القابلة للتدريب |
| `src/db/chroma_db.py` | Chroma | فهرس المتجهات للبحث الدلالي |
| `src/core/preference_store.py` | JSON + flock | تفضيلات المستخدم (provisional→stable) |
| `src/core/undo_log.py` | JSON | سجل التراجع (batch_id + checksum + `requires_recovery`) |
| `src/core/action_log.py` | JSON/CSV/HTML | سجل العمليات الدائم (فلاتر، إحصاءات، RLock) |

## طبقات الأمان (بالترتيب)

1. **الحاجز أولاً** (ADR-0004): `sensitive_barrier.py` — أي قراءة محتوى تسبقها `is_sensitive_path`؛ وضع طبي؛ O_NOFOLLOW. توثيق: `docs/SENSITIVE_BARRIER.md`.
2. **المراجعة إلزامية**: كل تنفيذ يعيد `batch_id` ويمرّ بقائمة مقبولة.
3. **SafeMover** (ADR-0001): لاحقة تصاعدية عند التضارب، `overwrite` محظور مطلقاً، no-op محدد بدقة، ذرّي بتحقق SHA.
4. **التراجع**: UndoLog بعقد استرداد ثلاثي الحالات (`requires_recovery`) — التراجع نفسه يمر عبر SafeMover.
5. **الخصوصية**: scrubber للنصوص، صفر نصوص ملفات في السجلات، وضع طبي مجهّل.

## الاختبارات وCI

- `python-ci.yml`: fail-closed، مصفوفة Python 3.10/3.11، ruff حاجز — **لا يُعدل** (بوابة DELTA_SPEC 5).
- `scripts/verify.sh`: بوابة ما قبل الالتزام في جلسات التطوير.
- الاختبارات اصطناعية (`tmp_path`) — لا قرص حقيقي ولا شبكة؛ Ollama يُحاكى دائماً.
- CI إضافي: `ci-kimi-review.yml` (مراجعة آلية للـPRs)، `build-apk.yml`، `generate-context.yml`.

## القرارات المعمارية (ADRs)

| ADR | القرار |
|---|---|
| [0001](adr/0001-suffix-on-collision-and-overwrite-forbidden.md) | تضارب الوجهة → لاحقة إلزامية، overwrite ممنوع مطلقاً |
| [0002](adr/0002-local-first-ollama.md) | Local-first — كل الذكاء عبر Ollama المحلي، بلا API سحابي |
| [0003](adr/0003-sqlite-stdlib-no-orm.md) | SQLite stdlib + JSON/flock — لا SQLAlchemy ولا Alembic |
| [0004](adr/0004-barrier-first.md) | الحاجز قبل أي قراءة محتوى — القراءة الممنوعة تُحجب لا تُسجَّل محتواها |
| [0005](adr/0005-no-permanent-delete.md) | لا حذف نهائي — send2trash/وسم/عزل فقط |
| [0006](adr/0006-mit-no-gpl-copy.md) | ترخيص MIT — محاكاة أنماط نظيفة الغرفة، لا نسخ كود GPL |

## المسائل المفتوحة (تُحسم في DELTA_SPEC)

كاش المحتوى (D2)، schema_version (D5)، rename وقوالب الوجهة (D7 — محجوبة حتى حسم #95)،
الجسر الموحد rules→AI (D9)، CLI حقيقي (D11) — تفاصيل كل بند ومعايير قبوله في
[docs/DELTA_SPEC.md](DELTA_SPEC.md).
