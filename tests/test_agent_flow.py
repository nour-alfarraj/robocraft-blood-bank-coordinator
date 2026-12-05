import os
import subprocess
import sys

import pytest

from app import agent
from app.db import get_conn
from app.tools import ToolError


def _regenerate_scenario(scenario):
    db_path = os.environ["BLOODBANK_DB"]
    subprocess.run(
        [sys.executable, "data/generate_data.py", "--out", db_path, "--scenario", scenario],
        check=True,
        cwd=os.path.dirname(os.path.dirname(__file__)),
    )


def test_full_flow_nothing_executes_before_approval(fresh_db):
    _regenerate_scenario("acute_shortage")

    result = agent.run_coordinator(hospital_id=1, blood_type="O-")
    assert result["status"] == "pending_approval"
    request_id = result["request_id"]

    with get_conn() as conn:
        notif_count = conn.execute("SELECT COUNT(*) AS c FROM notifications").fetchone()["c"]
    assert notif_count == 0  # no real-looking side effect before a human decides

    plan = agent.get_plan(request_id)
    assert plan["status"] == "pending_approval"
    assert plan["plan"]["proposed_action"] in ("surplus_transfer", "donor_appeal")


def test_approve_executes_and_notifies(fresh_db):
    _regenerate_scenario("acute_shortage")
    result = agent.run_coordinator(hospital_id=1, blood_type="O-")
    request_id = result["request_id"]

    outcome = agent.approve_plan(request_id, approver="dr.officer", decision="approve")
    assert outcome["status"] == "executed"

    plan = agent.get_plan(request_id)
    assert plan["status"] == "executed"

    with get_conn() as conn:
        notif_count = conn.execute(
            "SELECT COUNT(*) AS c FROM notifications WHERE request_id=?", (request_id,)
        ).fetchone()["c"]
    assert notif_count == 1


def test_reject_does_not_execute():
    result = agent.run_coordinator(hospital_id=2, blood_type="AB-")
    request_id = result["request_id"]
    if result["status"] != "pending_approval":
        pytest.skip("no shortage generated for this seed/hospital/type combination")

    outcome = agent.approve_plan(request_id, approver="dr.officer", decision="reject")
    assert outcome["status"] == "rejected"

    with get_conn() as conn:
        notif_count = conn.execute(
            "SELECT COUNT(*) AS c FROM notifications WHERE request_id=?", (request_id,)
        ).fetchone()["c"]
    assert notif_count == 0


def test_cannot_approve_twice():
    _regenerate_scenario("acute_shortage")
    result = agent.run_coordinator(hospital_id=1, blood_type="O-")
    request_id = result["request_id"]
    agent.approve_plan(request_id, approver="dr.officer", decision="approve")

    with pytest.raises(ToolError):
        agent.approve_plan(request_id, approver="dr.officer", decision="approve")


def test_missing_usage_data_does_not_crash_the_agent():
    _regenerate_scenario("missing_data")
    # hospital 8 has no usage_log rows at all in this scenario
    with pytest.raises(ToolError):
        agent.run_coordinator(hospital_id=8, blood_type="O-")


def test_new_event_supersedes_pending_plan():
    _regenerate_scenario("acute_shortage")
    first = agent.run_coordinator(hospital_id=1, blood_type="O-")
    assert first["status"] == "pending_approval"

    second = agent.reevaluate_if_new_event(hospital_id=1, blood_type="O-")
    assert second is not None
    assert second["request_id"] != first["request_id"]

    old_plan = agent.get_plan(first["request_id"])
    assert old_plan["status"] == "superseded"
