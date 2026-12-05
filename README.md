# Smart Blood Bank Coordinator

وكيل ذكي لتنسيق الاستجابة عند نقص مخزون الدم في المستشفيات — مسار "الطوارئ وإدارة الأزمات"،
مسابقة RoboCraft 2.0.0 (IEEE RAS – جامعة جدارا).

## المتطلبات
- Python 3.10+ (لا حاجة لأي خدمة خارجية أو مفتاح API لتشغيل العرض).

## خطوات التشغيل (جرّبها أول مرة بهذه الخطوات فقط)

```powershell
python -m venv .venv
.venv\Scripts\pip install -r requirements.txt
.venv\Scripts\python data\generate_data.py --scenario acute_shortage
.venv\Scripts\python scripts\demo_scenario.py
```

هذا يولّد قاعدة بيانات اصطناعية جاهزة، ثم يشغّل حالة كاملة من الحدث إلى نقطة الموافقة ثم التنفيذ،
ويطبع كل خطوة اتخذها الوكيل بنفسه.

## تشغيل الخدمة كاملة (FastAPI)

يوجد محرّكان (`AGENT_ENGINE`)، وكلاهما يكتب لنفس قاعدة البيانات ويُفحص عبر نفس المسارات:

- **`deterministic`** (الافتراضي): لا يحتاج أي مفتاح API ولا إنترنت. هذا ما يُستخدم بجلسة
  الفحص السريع والفيديو لأنه الأكثر ثباتًا.
- **`langgraph`**: `StateGraph` حقيقي من LangGraph مع `interrupt()` فعلي لنقطة الموافقة
  البشرية (`app/langgraph_agent.py`)، مطابق لما ورد بمقترح المرحلة الأولى.

```powershell
.venv\Scripts\python data\generate_data.py --scenario acute_shortage
.venv\Scripts\uvicorn app.main:app --reload
# أو لتشغيل محرك LangGraph:
$env:AGENT_ENGINE="langgraph"; .venv\Scripts\uvicorn app.main:app --reload
```

ثم:
```powershell
# 1) حدث نقص المخزون (المدخل)
curl -X POST http://127.0.0.1:8000/events/stock-drop -H "Content-Type: application/json" -d "{\"hospital_id\": 1, \"blood_type\": \"O-\"}"

# 2) عرض الخطة المقترحة (request_id من الرد السابق)
curl http://127.0.0.1:8000/plans/1

# 3) نقطة الموافقة البشرية
curl -X POST http://127.0.0.1:8000/plans/1/decision -H "Content-Type: application/json" -d "{\"approver\": \"dr.ahmad\", \"decision\": \"approve\"}"
```

## الحالات التجريبية الجاهزة

| السيناريو | أمر التوليد | ما يختبره |
|---|---|---|
| `normal` | `python data/generate_data.py --scenario normal` | تدفق عادي، قد لا يوجد نقص |
| `acute_shortage` | `python data/generate_data.py --scenario acute_shortage` | O- شبه منعدم، لا فائض، يلجأ لمتبرعين (هذا ما يُستخدم في `demo_scenario.py` والفيديو) |
| `missing_data` | `python data/generate_data.py --scenario missing_data` | مستشفى بلا سجل استهلاك: الوكيل يتوقف ويبلّغ بدل الانهيار أو التخمين |

## تشغيل الاختبارات

```powershell
.venv\Scripts\pytest -q
```

31 اختبارًا (13 للمحرك الحتمي + 4 لمحرك LangGraph + 14 اختبار أمان)، من أهمها: لا يحدث أي تنفيذ
حقيقي (تحديث سجل / إشعار) قبل قرار بشري صريح، وأن الرفض لا ينفّذ شيئًا، وأن حدثًا جديدًا أثناء
الانتظار يُعيد حساب الخطة بدل تنفيذ القديمة، وأن محرك LangGraph يتوقف فعليًا عند `interrupt()` ولا
يكمل إلا بـ `Command(resume=...)` صريح. تقرير اختبارات الأمان الكامل في
`docs/security_test_report.md`.

## هيكلية المشروع

```
app/
  tools.py             الأدوات الست الحقيقية (قاعدة بيانات فعلية، لا محاكاة)
  agent.py             المحرك الحتمي الافتراضي (zero-dependency، موثوق للعرض الحي)
  langgraph_agent.py   محرك LangGraph (StateGraph + interrupt فعلي)، يستخدم نفس الأدوات
  guardrails.py        تحقق من صحة المدخلات (Pydantic)
  main.py              خدمة FastAPI، تختار المحرك عبر AGENT_ENGINE
data/
  schema.sql         بنية قاعدة البيانات
  generate_data.py    توليد بيانات اصطناعية قابل لإعادة التشغيل (seed ثابتة)
docs/
  technical_description.md   الوصف التقني الموجز (القسم الرابع من متطلبات التسليم)
  data_source_statement.md   بيان مصدر البيانات (القسم الخامس)
tests/           13 اختبار pytest
scripts/demo_scenario.py   سكربت عرض سريع لحالة كاملة
```

## ما أُنجز فعليًا

- الأدوات الست تعمل على قاعدة بيانات SQLite حقيقية مولّدة محليًا.
- الوكيل يستقبل حدثًا، يقسّمه إلى خطوات بنفسه (تفرّع حقيقي حسب نتائج الأدوات: يبحث عن متبرعين
  فقط إذا كان الفائض غير كافٍ)، ويتوقف عند نقطة موافقة بشرية قبل أي تنفيذ.
- إعادة التقييم عند وصول حدث جديد أثناء انتظار الموافقة (`reevaluate_if_new_event`).
- التعامل مع الأخطاء: بيانات ناقصة أو مستشفى غير معروف → توقف وإبلاغ، لا انهيار ولا تخمين.
- واجهة FastAPI + سجل تدقيق (`audit_log`) لكل قرار وكل تنفيذ.

## ما لم يُنجز بعد (بصراحة)

- واجهة الاستخدام (UI) للمسؤول لا تزال عبر curl/الفيديو فقط؛ لم تُبنَ واجهة ويب بعد.
- محرك LangGraph موجود وشغال ومختبر (4 اختبارات) لكن بدون تدخل نموذج لغوي فعلي باختيار الخطوة
  التالية بعد — القرارات داخل كل عقدة (node) حتمية حتى الآن. استخدام نموذج لغوي حقيقي
  (`OPENAI_API_KEY`) لاختيار الأداة التالية مكتوب لكنه غير مختبر بمفتاح حقيقي حتى الآن.
  الوضع الافتراضي والموثوق للعرض هو المحرك الحتمي (`AGENT_ENGINE=deterministic`)، وهذا مقصود:
  الموثوقية مقدَّمة على عرض القدرة على استخدام نموذج لغوي، لأن معيار "الثبات" يزن أكثر بهذه المرحلة.
- اختبارات أمان أساسية مكتوبة ومُشغَّلة (14 اختبارًا: حقن تعليمات، تجاوز الموافقة، تسريب بيانات —
  انظر `docs/security_test_report.md`). لم يُختبر بعد: اختبار حمل/إجهاد، وحقن تعليمات داخل وضع
  النموذج اللغوي الفعلي (غير مفعَّل بالعرض الافتراضي أصلًا).
- `notification_send` يسجّل الإشعار في قاعدة البيانات فقط ولا يرسل بريدًا أو Webhook حقيقيًا (موضَّح
  بوضوح في الكود والوصف التقني).

## التكلفة التشغيلية الشهرية التقديرية
انظر `docs/technical_description.md`.
