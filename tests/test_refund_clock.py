"""RBI refund clock (dbt model recon_refund_clock), recounted in plain Python.

The model works out, for every "charged, but we said failed" UPI payment, when each recon
schedule would flag it and what RBI compensation would be owed. Here the same thing is done
again with a simple loop, straight from the rule, and the two must agree on every row.
"""

from datetime import timedelta
from pathlib import Path

import yaml

DBT_VARS = yaml.safe_load((Path(__file__).resolve().parents[1] / "dbt" / "dbt_project.yml").read_text())["vars"]
SCHEDULES = {"Daily": {1, 2, 3, 4, 5, 6, 7}, "Twice a week": {1, 4}, "Weekly": {1}}   # isoweekday: 1 = Monday


def first_run_on_or_after(day, run_days):
    while day.isoweekday() not in run_days:
        day += timedelta(days=1)
    return day


def test_refund_clock_matches_a_plain_python_recount(built):
    con = built["con"]
    charged_but_failed = con.execute("""
        SELECT r.txn_id, p.payment_date, r.first_settlement_date
        FROM recon_breaks r JOIN stg_payments p USING (txn_id)
        WHERE r.recon_status = 'STATUS_MISMATCH' AND r.channel = 'UPI'""").fetchall()
    assert len(charged_but_failed) > 20, "the test data should contain charged-but-failed payments"

    expected = {}
    for txn_id, payment_date, bank_file_date in charged_but_failed:
        deadline = payment_date + timedelta(days=DBT_VARS["rbi_refund_deadline_days"])
        for cadence, run_days in SCHEDULES.items():
            flagged = first_run_on_or_after(bank_file_date + timedelta(days=DBT_VARS["bank_file_pickup_days"]), run_days)
            refunded = flagged + timedelta(days=DBT_VARS["refund_turnaround_days"])
            days_late = max(0, (refunded - deadline).days)
            expected[(txn_id, cadence)] = (flagged, days_late * DBT_VARS["rbi_compensation_paise_per_day"])

    got = con.execute("SELECT txn_id, cadence, flagged_on, compensation_paise FROM recon_refund_clock").fetchall()
    assert {(t, c): (f, comp) for t, c, f, comp in got} == expected


def test_running_recon_less_often_costs_more(built):
    totals = dict(built["con"].execute("""
        SELECT cadence, SUM(compensation_paise) FROM recon_refund_clock GROUP BY cadence""").fetchall())
    assert totals["Daily"] <= totals["Twice a week"] <= totals["Weekly"]
    assert totals["Weekly"] > 0, "weekly recon should miss some deadlines"
