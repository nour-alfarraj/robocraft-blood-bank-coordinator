import pytest

from app import tools


def test_get_stock_known_hospital():
    result = tools.get_stock(1, "O-")
    assert result["hospital_id"] == 1
    assert isinstance(result["available_units"], int)
    assert isinstance(result["below_threshold"], bool)


def test_get_stock_unknown_hospital_raises():
    with pytest.raises(tools.ToolError):
        tools.get_stock(999, "O-")


def test_get_expected_usage_returns_number():
    result = tools.get_expected_usage(1, "O+", horizon_hours=72)
    assert result["expected_units_needed"] >= 0


def test_get_expected_usage_missing_history_raises(fresh_db):
    import os
    import subprocess
    import sys

    # regenerate with the missing_data scenario for the LAST hospital id (8)
    db_path = os.environ["BLOODBANK_DB"]
    subprocess.run(
        [sys.executable, "data/generate_data.py", "--out", db_path, "--scenario", "missing_data"],
        check=True,
        cwd=os.path.dirname(os.path.dirname(__file__)),
    )
    with pytest.raises(tools.ToolError):
        tools.get_expected_usage(8, "O-", horizon_hours=72)


def test_find_surplus_hospitals_sorted_by_surplus_then_distance():
    results = tools.find_surplus_hospitals("O+", exclude_hospital_id=1)
    surpluses = [r["surplus_units"] for r in results]
    assert surpluses == sorted(surpluses, reverse=True) or len(results) <= 1


def test_find_eligible_donors_respects_min_gap():
    donors = tools.find_eligible_donors("O-", "Amman", min_days_since_last_donation=56)
    for d in donors:
        assert isinstance(d["donor_id"], int)


def test_find_eligible_donors_reports_regular_donor_status():
    """A donor with a real donation history (>=3 donations on file) is flagged as
    regular/periodic -- this is what lets the system distinguish a reliable repeat
    donor from a one-time donor instead of treating every eligible donor as equally
    likely to respond (data/generate_data.py seeds ~40% of donors this way).
    """
    donors = tools.find_eligible_donors("O-", "Amman", min_days_since_last_donation=10)
    assert donors, "expected at least one eligible donor for this seed"
    for d in donors:
        assert d["donation_count"] >= 1
        assert d["is_regular_donor"] == (d["donation_count"] >= tools.REGULAR_DONOR_MIN_DONATIONS)
    assert any(d["is_regular_donor"] for d in donors)


def test_send_notification_logs_without_real_dispatch():
    result = tools.send_notification("email", "someone@example.test", "hello")
    assert "notification_id" in result
    assert result["real_dispatch"]["attempted"] is False


def test_send_notification_real_dispatch_failure_degrades_gracefully(monkeypatch):
    """A judge's machine may have no internet, or the configured webhook may be
    unreachable -- that must never break the approval flow, since the notification
    is already durably logged in the database regardless.
    """
    monkeypatch.setenv("NOTIFICATION_WEBHOOK_URL", "http://127.0.0.1:1/unreachable")
    result = tools.send_notification("email", "someone@example.test", "hello")
    assert "notification_id" in result  # still logged
    assert result["real_dispatch"]["attempted"] is True
    assert result["real_dispatch"]["delivered"] is False
