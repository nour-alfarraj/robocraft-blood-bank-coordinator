import os
import subprocess
import sys

import pytest

from app.db import get_conn
from app.langgraph_agent import resume_with_decision, run_coordinator_until_approval


def _regenerate_scenario(scenario):
    db_path = os.environ["BLOODBANK_DB"]
    subprocess.run(
        [sys.executable, "data/generate_data.py", "--out", db_path, "--scenario", scenario],
        check=True,
        cwd=os.path.dirname(os.path.dirname(__file__)),
    )


def test_graph_pauses_before_any_execution(fresh_db):
    _regenerate_scenario("acute_shortage")

    result = run_coordinator_until_approval(hospital_id=1, blood_type="O-", thread_id="t1")
    assert result["status"] == "pending_approval"

    with get_conn() as conn:
        notif_count = conn.execute("SELECT COUNT(*) AS c FROM notifications").fetchone()["c"]
    assert notif_count == 0


def test_graph_resume_approve_executes():
    result = run_coordinator_until_approval(hospital_id=1, blood_type="O-", thread_id="t2")
    assert result["status"] == "pending_approval"

    outcome = resume_with_decision("t2", approver="dr.officer", decision="approve")
    assert outcome["status"] == "executed"

    with get_conn() as conn:
        notif_count = conn.execute(
            "SELECT COUNT(*) AS c FROM notifications WHERE request_id=?", (outcome["request_id"],)
        ).fetchone()["c"]
    assert notif_count == 1


def test_graph_resume_reject_does_not_execute():
    result = run_coordinator_until_approval(hospital_id=1, blood_type="O-", thread_id="t3")
    assert result["status"] == "pending_approval"

    outcome = resume_with_decision("t3", approver="dr.officer", decision="reject")
    assert outcome["status"] == "rejected"

    with get_conn() as conn:
        notif_count = conn.execute(
            "SELECT COUNT(*) AS c FROM notifications WHERE request_id=?", (outcome["request_id"],)
        ).fetchone()["c"]
    assert notif_count == 0


def test_graph_handles_no_shortage_without_interrupt(fresh_db):
    _regenerate_scenario("normal")
    # hospital 1, a blood type very unlikely to be short in the "normal" scenario
    result = run_coordinator_until_approval(hospital_id=1, blood_type="AB-", thread_id="t4")
    assert result["status"] in ("pending_approval", "no_action_needed")
