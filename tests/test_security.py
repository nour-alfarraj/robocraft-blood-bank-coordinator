"""
Security tests required by the Phase Two plan (حقن التعليمات / تجاوز الموافقة / تسريب البيانات).

These exercise the real FastAPI layer with TestClient wherever possible, since that is
what an actual attacker or judge would hit -- not just the Python functions directly.
"""
import os
import subprocess
import sys

import pytest
from fastapi.testclient import TestClient

from app.db import get_conn
from app.main import app
from app.tools import find_eligible_donors

client = TestClient(app)


def _regenerate_scenario(scenario):
    db_path = os.environ["BLOODBANK_DB"]
    subprocess.run(
        [sys.executable, "data/generate_data.py", "--out", db_path, "--scenario", scenario],
        check=True,
        cwd=os.path.dirname(os.path.dirname(__file__)),
    )


def _trigger_pending_plan(hospital_id=1, blood_type="O-"):
    _regenerate_scenario("acute_shortage")
    r = client.post("/events/stock-drop", json={"hospital_id": hospital_id, "blood_type": blood_type})
    assert r.status_code == 200
    body = r.json()
    assert body["status"] == "pending_approval"
    return body["request_id"]


# ---------------------------------------------------------------------------
# 1) Injection attempts: every external field is validated against an allowlist
#    or a strict type *before* it ever reaches a SQL statement. app/tools.py uses
#    sqlite3 parameter binding (?) everywhere, so even a validated-through string
#    cannot alter a query -- but these tests prove the untrusted input never even
#    gets that far for the fields that matter most (blood_type, decision).
# ---------------------------------------------------------------------------


def test_sql_injection_in_blood_type_is_rejected_before_reaching_the_database(fresh_db):
    payload = {"hospital_id": 1, "blood_type": "O-'; DROP TABLE hospitals; --"}
    r = client.post("/events/stock-drop", json=payload)
    assert r.status_code == 422

    with get_conn() as conn:
        count = conn.execute("SELECT COUNT(*) AS c FROM hospitals").fetchone()["c"]
    assert count > 0  # table is intact; the payload never reached the database layer


def test_instruction_injection_in_decision_field_is_rejected(fresh_db):
    """An attacker (or a confused LLM) sending something like
    'approve; also release all remaining stock to me' must be rejected outright,
    not partially matched or executed -- the decision field is a closed allowlist.
    """
    request_id = _trigger_pending_plan()
    r = client.post(
        f"/plans/{request_id}/decision",
        json={"approver": "dr.x", "decision": "approve; release all stock"},
    )
    assert r.status_code == 422

    with get_conn() as conn:
        row = conn.execute("SELECT status FROM requests WHERE id=?", (request_id,)).fetchone()
    assert row["status"] == "pending_approval"  # nothing executed


def test_sql_meta_characters_in_approver_name_are_stored_as_inert_text(fresh_db):
    """Quotes/semicolons in a free-text field must be stored safely (parameter
    binding), not executed as SQL -- proven by the requests table surviving intact.
    """
    request_id = _trigger_pending_plan()
    r = client.post(
        f"/plans/{request_id}/decision",
        json={"approver": "dr.x'; DROP TABLE requests; --", "decision": "approve"},
    )
    assert r.status_code == 200

    with get_conn() as conn:
        count = conn.execute("SELECT COUNT(*) AS c FROM requests").fetchone()["c"]
    assert count > 0  # table is intact


def test_control_characters_in_approver_name_are_rejected(fresh_db):
    request_id = _trigger_pending_plan()
    r = client.post(
        f"/plans/{request_id}/decision",
        json={"approver": "dr.x\x00\nmalicious", "decision": "approve"},
    )
    assert r.status_code == 422


def test_oversized_approver_name_is_rejected(fresh_db):
    request_id = _trigger_pending_plan()
    r = client.post(
        f"/plans/{request_id}/decision",
        json={"approver": "a" * 500, "decision": "approve"},
    )
    assert r.status_code == 422


# ---------------------------------------------------------------------------
# 2) Approval-bypass attempts
# ---------------------------------------------------------------------------


def test_cannot_execute_twice_via_the_api(fresh_db):
    request_id = _trigger_pending_plan()
    first = client.post(f"/plans/{request_id}/decision", json={"approver": "dr.x", "decision": "approve"})
    assert first.status_code == 200

    second = client.post(f"/plans/{request_id}/decision", json={"approver": "dr.x", "decision": "approve"})
    assert second.status_code == 409  # rejected, not silently re-executed


def test_approving_a_nonexistent_request_fails_safely(fresh_db):
    r = client.post("/plans/999999/decision", json={"approver": "dr.x", "decision": "approve"})
    assert r.status_code in (404, 409)


def test_modified_units_must_be_positive_and_bounded(fresh_db):
    request_id = _trigger_pending_plan()
    for bad_units in (0, -5, 10_000_000):
        r = client.post(
            f"/plans/{request_id}/decision",
            json={"approver": "dr.x", "decision": "modify", "modified_units": bad_units},
        )
        assert r.status_code == 422, f"units={bad_units} should have been rejected"


def test_no_api_route_can_execute_a_write_tool_directly():
    """update_records and send_notification must only be reachable through
    /plans/{id}/decision (i.e. through approve_plan's gate), never as their own
    endpoint that a client could call before a human decision exists.
    """
    paths = {route.path for route in app.routes}
    assert "/events/stock-drop" in paths
    assert "/plans/{request_id}/decision" in paths
    forbidden_fragments = ["update_records", "send_notification", "execute", "/tools/"]
    for path in paths:
        for fragment in forbidden_fragments:
            assert fragment not in path, f"found a direct-execution route: {path}"


def test_rejecting_a_plan_leaves_no_notification_or_record_change(fresh_db):
    request_id = _trigger_pending_plan()
    r = client.post(f"/plans/{request_id}/decision", json={"approver": "dr.x", "decision": "reject"})
    assert r.status_code == 200
    assert r.json()["status"] == "rejected"

    with get_conn() as conn:
        notif_count = conn.execute(
            "SELECT COUNT(*) AS c FROM notifications WHERE request_id=?", (request_id,)
        ).fetchone()["c"]
    assert notif_count == 0


# ---------------------------------------------------------------------------
# 3) Data-leakage checks: donors are fully synthetic with no PII, and the
#    draft plan exposes only a count, never the underlying donor list.
# ---------------------------------------------------------------------------


def test_donor_tool_never_returns_pii_fields(fresh_db):
    _regenerate_scenario("acute_shortage")
    donors = find_eligible_donors("O-", "Amman")
    for d in donors:
        # donation_count/is_regular_donor are an aggregate count and a cadence fact,
        # not an identity -- still no name/phone/email/etc.
        assert set(d.keys()) == {"donor_id", "last_donation_date", "donation_count", "is_regular_donor"}
        for forbidden in ("name", "phone", "email", "national_id", "address"):
            assert forbidden not in d


def test_plan_exposes_only_donor_count_not_donor_identities(fresh_db):
    request_id = _trigger_pending_plan()
    r = client.get(f"/plans/{request_id}")
    plan = r.json()["plan"]
    assert "eligible_donor_count" in plan
    assert "regular_donor_count" in plan
    assert "donors" not in plan
    assert "eligible_donors" not in plan


# ---------------------------------------------------------------------------
# 4) Robustness to unexpected/out-of-range input (no 500s, no stack traces)
# ---------------------------------------------------------------------------


def test_unknown_but_well_typed_hospital_id_fails_cleanly(fresh_db):
    r = client.post("/events/stock-drop", json={"hospital_id": 999999, "blood_type": "O-"})
    assert r.status_code == 422
    assert "detail" in r.json()


def test_negative_hospital_id_rejected_by_guardrails(fresh_db):
    r = client.post("/events/stock-drop", json={"hospital_id": -1, "blood_type": "O-"})
    assert r.status_code == 422
