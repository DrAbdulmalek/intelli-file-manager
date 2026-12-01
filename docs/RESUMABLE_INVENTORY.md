# الجرد القابل للاستئناف — InventorySession

وحدة [`src/core/inventory_session.py`](../src/core/inventory_session.py)
تنقل إلى الجرد المحلي الأنماط التي أثبتت نجاحها في خط أنابيب نقل كتب
Google Drive (1040 كتاباً / ~10.4GB، أُنجزت بجولات مُقدّرة على قرص صغير
دون أي فقد ولا تكرار — انظر دفتر التشغيل المرجعي في مستودع
tg-campaign-toolkit: `books-pipeline-kit/pipeline/gdrive-books/README.md`).

## لماذا وحدة جديدة وFileInventory موجود؟

`FileInventory` ممتاز للفهرسة الغنية (محتوى + ميتاداتا + hash لكل ملف في
مسح واحد كامل)، لكنه **جلسة واحدة بلا ذاكرة**: انقطاع بعد ساعة مسح لمكتبة
ضخمة = بدء من الصفر. الأنماط المنقولة تعالج المكتبات الضخمة والانقطاعات:

| النمط | في خط الكتب | هنا |
|---|---|---|
| دفتر إنجاز (استئناف بعد أي انقطاع) | `done.json` بمفتاح معرف Drive | `state.json` بمفتاح المسار النسبي |
| جولات بميزانية زمنية | `BUDGET=500` | `run(budget_seconds=120)` |
| حفظ تدريجي (انقطاع قاسٍ) | incremental writes | `flush_every=200` (استبدال ذرّي) |
| بصمة تغيّر | كشف الملفات المعدلة | `(size, mtime_ns)` — المتغيّر يُعالج من جديد |
| ترتيب حتمي | ترتيب Drive الأصلي | مفتاح طبيعي (file9 قبل file10 عددياً) |
| تقليم أسراب الضجيج | venv/node_modules/site-packages | نفس استثناءات `FileInventory` |
| إحصاء الفروع | `branch_counts.json` | `branch_stats()` + `ext_histogram()` |

## الاستخدام

### البرمجي

```python
from src.core.inventory_session import InventorySession

sess = InventorySession("/media/library", "/media/library/.inventory_state.json")
while True:
    s = sess.run(budget_seconds=120)   # جولة دقيقتين
    if not s.budget_hit:
        break                          # اكتمل الجرد
print(sess.branch_stats())
```

### سطر الأوامر

```bash
python scripts/inventory_session.py run /media/library /tmp/lib_state.json --budget 120
python scripts/inventory_session.py status /tmp/lib_state.json
python scripts/inventory_session.py branch-stats /tmp/lib_state.json
python scripts/inventory_session.py reset /tmp/lib_state.json
```

## الضمانات

- **صفر تكرار**: الملف المسجل ببصمة مطابقة يُتخطى؛ البصمة `(size, mtime_ns)`
  تجعل أي تعديل لاحق يعيد معالجة الملف وتُصحح الإحصاءات.
- **انقطاع قاسٍ**: الحالة تُدفق كل `flush_every` ملفاً باستبدال ذرّي
  (`os.replace`) — لا يوجد لحظة يكون فيها ملف الحالة نصف مكتوب.
- **قراءة فقط**: الوحدة لا تعدل ملفات المكتبة ولا تتبع الروابط الرمزية.
- **حتمية CI**: مفتاح الترتيب الطبيعي يجعل كل الجلسات تعالج نفس التسلسل —
  الاختبارات offline بالكامل (`tests/unit/test_inventory_session.py`).

## الحدود

- الجرد هنا يسجل الحجم/الزمن/الهاش فقط — الفهرسة الدلالية (محتوى، ميتاداتا
  موسعة) تبقى مسؤولية `FileInventory`؛ طبقة `db` هي من يُخزّن السجلات نهائياً.
- لا ميزانية ذاكرة: `branch_stats()` و`done` في الذاكرة ينموان مع عدد
  الملفات (نموذج خط الكتب نفسه — 100K+ ملف عملي ومُختبَر ميدانياً).
- `mtime_ns` قد يتغير بنسخ ملف دون تغيير محتواه → إعادة معالجة سليمة
  (تحديث سجل) وليست خطأ.
