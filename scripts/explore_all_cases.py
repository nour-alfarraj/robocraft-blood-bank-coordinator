# -*- coding: utf-8 -*-
"""
Walks through every behaviourally-distinct case the agent can hit, across all three
data scenarios, and prints a short judge-style Q&A tip for each. This is a TEAM
PREPARATION tool (not a submission deliverable) -- the goal is that every member can
answer "why did it do X here?" without hesitating.

Run:
    python scripts/explore_all_cases.py

Pure Python, no PowerShell/curl needed, no encoding issues with Arabic text.
"""
import io
import os
import subprocess
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

ROOT = os.path.dirname(os.path.dirname(__file__))
BLOOD_TYPES = ["O-", "O+", "A-", "A+", "B-", "B+", "AB-", "AB+"]


def regenerate(scenario):
    subprocess.run(
        [sys.executable, "data/generate_data.py", "--scenario", scenario],
        check=True,
        cwd=ROOT,
        stdout=subprocess.DEVNULL,
    )


def header(title):
    print("\n" + "=" * 78)
    print(title)
    print("=" * 78)


def show_case(label, tip, result):
    print(f"\n--- {label} ---")
    if "plan" in result:
        plan = result["plan"]
        print(f"  proposed_action     : {plan['proposed_action']}")
        print(f"  units_needed        : {plan['units_needed']}")
        print(f"  justification       : {plan['justification']}")
    else:
        print(f"  status              : {result.get('status')}")
    print(f"  [سؤال محكّم محتمل]  : {tip}")


def main():
    # Import here (after sys.path is set) so this works when run as a plain script.
    from app import agent
    from app.tools import ToolError, get_stock

    found = set()

    # ------------------------------------------------------------------
    # Case 1 & 2: real shortage (below_threshold) -> donor_appeal vs surplus_transfer
    # Case 3: triggered by expiry alone, even though stock is NOT below threshold
    # Case 4: no shortage at all -> no_action_needed
    # ------------------------------------------------------------------
    for scenario in ("normal", "acute_shortage"):
        regenerate(scenario)
        header(f"سيناريو البيانات: {scenario}")

        for hospital_id in range(1, 9):
            for blood_type in BLOOD_TYPES:
                stock = get_stock(hospital_id, blood_type)
                shortage_trigger = stock["below_threshold"] or stock["expiring_soon_unit_ids"]

                if not shortage_trigger and "no_action" not in found:
                    result = agent.run_coordinator(hospital_id, blood_type)
                    if result["status"] == "no_action_needed":
                        found.add("no_action")
                        show_case(
                            f"لا يوجد نقص (hospital_id={hospital_id}, {blood_type})",
                            "ليش الوكيل ما سوى إشي هون؟ → لأنه المخزون فوق الحد الأدنى ولا توجد "
                            "وحدات قريبة من الانتهاء؛ لا داعي لأي تدخل، والنظام بيتجنب إزعاج "
                            "المسؤول بلا داعي.",
                            result,
                        )
                    continue

                if not shortage_trigger:
                    continue

                try:
                    result = agent.run_coordinator(hospital_id, blood_type)
                except ToolError:
                    continue

                if result["status"] != "pending_approval":
                    continue

                plan = result["plan"]

                if stock["below_threshold"] and plan["proposed_action"] == "donor_appeal" and "shortage_donor" not in found:
                    found.add("shortage_donor")
                    show_case(
                        f"نقص فعلي، لا فائض كافٍ (hospital_id={hospital_id}, {blood_type})",
                        "ليش نداء متبرعين مش نقل من مستشفى تاني؟ → لأنه مجموع الفائض بكل "
                        "المستشفيات الأخرى أقل من العدد المطلوب (شوفي حقل surplus_candidate=null "
                        "وtrace خطوة find_surplus_hospitals).",
                        result,
                    )

                elif stock["below_threshold"] and plan["proposed_action"] == "surplus_transfer" and "shortage_surplus" not in found:
                    found.add("shortage_surplus")
                    show_case(
                        f"نقص فعلي، يوجد فائض كافٍ (hospital_id={hospital_id}, {blood_type})",
                        "ليش اختار هاد المستشفى بالذات للنقل؟ → الأكبر فائضًا أولًا، ثم الأقرب "
                        "مسافة (شوفي surplus_candidate وقارنيه بباقي القائمة بالـtrace).",
                        result,
                    )

                elif not stock["below_threshold"] and "expiry_only" not in found:
                    found.add("expiry_only")
                    show_case(
                        f"المخزون فوق الحد الأدنى لكن وحدات قريبة الانتهاء (hospital_id={hospital_id}, {blood_type})",
                        "ليش الوكيل تحرك مع إنه below_threshold=false؟ → لأنه عنده سبب تحرك "
                        "ثاني غير النقص: وحدة ع وشك الانتهاء (expiring_soon_unit_ids غير فارغة) "
                        "لازم تتوزع قبل ما تضيع.",
                        result,
                    )

                if len(found) >= 4:
                    break
            if len(found) >= 4:
                break

    # ------------------------------------------------------------------
    # Case 5: missing usage history -> the agent STOPS and reports, never guesses
    # ------------------------------------------------------------------
    header("سيناريو البيانات: missing_data")
    regenerate("missing_data")
    from app.tools import ToolError as _ToolError  # re-import for clarity in this block

    try:
        agent.run_coordinator(hospital_id=8, blood_type="O-")
        print("\n--- (تحذير: كان متوقع خطأ هون ولم يحدث) ---")
    except _ToolError as e:
        print("\n--- بيانات ناقصة: لا سجل استهلاك لهذا المستشفى ---")
        print(f"  ToolError مرفوع     : {e}")
        print(
            "  [سؤال محكّم محتمل]  : شو بيصير لو البيانات ناقصة؟ → الوكيل يتوقف فورًا "
            "برسالة خطأ واضحة (422 عبر الـAPI)، ولا يخمّن رقمًا ولا ينهار بخطأ غامض."
        )

    # ------------------------------------------------------------------
    # Case 6, 7, 8: the three possible human decisions
    # ------------------------------------------------------------------
    header("القرارات البشرية الثلاثة الممكنة")
    regenerate("acute_shortage")

    r1 = agent.run_coordinator(1, "O-")
    out1 = agent.approve_plan(r1["request_id"], approver="dr.approve-demo", decision="approve")
    print(f"\n--- approve ---\n  النتيجة: {out1}")
    print("  [سؤال محكّم محتمل]  : شو الفرق بين approve وmodify؟ → approve ينفّذ العدد المقترح "
          "بالضبط؛ modify ينفّذ عددًا مختلفًا يحدده المسؤول (جرّبي reject تاني تحت).")

    r2 = agent.run_coordinator(2, "O-")
    out2 = agent.approve_plan(r2["request_id"], approver="dr.reject-demo", decision="reject")
    print(f"\n--- reject ---\n  النتيجة: {out2}")
    print("  [سؤال محكّم محتمل]  : شو بيصير للرفض؟ → لا تحديث سجلات، لا إشعار، الحالة تصبح "
          "'rejected' بشكل نهائي، موثّق بـaudit_log.")

    r3 = agent.run_coordinator(3, "O-")
    out3 = agent.approve_plan(r3["request_id"], approver="dr.modify-demo", decision="modify", modified_units=1)
    print(f"\n--- modify (تعديل العدد) ---\n  النتيجة: {out3}")
    print("  [سؤال محكّم محتمل]  : ليش نحتاج modify؟ → المسؤول البشري ممكن يشوف الموقف أوسع من "
          "الوكيل (مثلًا يعرف إنه في طلبية جاية)، فيعدّل العدد بدون ما يرفض الخطة كلها.")

    # ------------------------------------------------------------------
    # Case 9: a NEW event arrives while a plan is still awaiting approval.
    # The Phase 1 guide calls this out BY NAME as what judges look for in this
    # track ("أن يُظهر كيف يتصرف الوكيل عند تغيّر الموقف فجأة، فهذا جوهر المسار") --
    # this is arguably the single most important case to be able to explain live.
    # ------------------------------------------------------------------
    header("تغيّر الموقف أثناء انتظار الموافقة (جوهر مسار الطوارئ)")
    regenerate("acute_shortage")

    first = agent.run_coordinator(1, "O-")
    print(f"\n--- خطة أولى بانتظار الموافقة ---\n  request_id={first['request_id']}, status={first['status']}")

    refreshed = agent.reevaluate_if_new_event(hospital_id=1, blood_type="O-")
    print(f"\n--- وصل حدث جديد لنفس المستشفى/الفصيلة قبل ما حدا يوافق على الأولى ---")
    print(f"  الخطة الجديدة: request_id={refreshed['request_id']}, status={refreshed['status']}")

    old_plan = agent.get_plan(first["request_id"])
    print(f"  حالة الخطة القديمة الآن: {old_plan['status']}")
    print(
        "  [سؤال محكّم محتمل]  : شو بيصير لو تغيّر الموقف بينما الوكيل مستني موافقة؟ → "
        "الخطة القديمة تصير 'superseded' (ملغاة تلقائيًا) ويُعاد الحساب من الصفر على "
        "الوضع الجديد، بدل ما ينفّذ خطة مبنية على معلومات قديمة. هاد بالضبط جوهر مسار "
        "الطوارئ: إعادة ترتيب الأولويات عند تغيّر الظرف."
    )

    header("خلص. شغّلي pytest لو بدك تتأكدي إنه كل هاد موثّق باختبارات فعلية:")
    print("  .venv\\Scripts\\python -m pytest -q")


if __name__ == "__main__":
    main()
