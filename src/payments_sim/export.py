"""Export a small, shareable snapshot of the results for the dashboard.   Run: make export

The warehouse (data/payments.duckdb, over 100 MB) is rebuilt from scratch and never
goes to GitHub. The dashboard only needs the RESULTS: a few small tables, saved as
Parquet (a compact file format that keeps column types) in dashboard/data/, which
IS committed. Streamlit Cloud then serves the dashboard straight from the repository,
with no database, dbt or model to install.

summary.json also carries the scorecard from evaluate.py (how the pipeline did
against the answer key), as totals only: no per-payment answers leave this machine.
"""

import json
from datetime import date, datetime, timezone
from decimal import Decimal
from pathlib import Path

import duckdb
import pandas as pd

from .config import PipelineError
from .evaluate import fraud_report, grade_recon, load_recon_breaks

OUT_DIR = Path("dashboard/data")

QUERIES = {
    # one row per day: volume, success rates, value, refunds, chargebacks
    "daily_kpis": "SELECT * FROM daily_kpis ORDER BY payment_date",

    "merchants": """
        SELECT merchant_id, merchant_name, merchant_category, merchant_city
        FROM dim_merchant""",

    # every (txn_type, status) pair with its count and money: the recon scoreboard
    "recon_summary": """
        SELECT txn_type, recon_status, is_break,
               COUNT(*) AS lines,
               SUM(break_value_paise)::BIGINT AS break_value_paise
        FROM recon_results
        GROUP BY ALL""",

    # the ops work queue
    "recon_breaks": """
        SELECT recon_key, txn_type, rrn, txn_id, merchant_id, channel, recon_status,
               money_direction, expected_net_paise, bank_net_paise, difference_paise,
               break_value_paise, expected_settlement_date, last_settlement_date,
               banking_days_late, days_overdue, suggested_action
        FROM recon_breaks""",

    # RBI refund clock: every charged-but-failed UPI payment, once per recon schedule
    "refund_clock": """
        SELECT txn_id, cadence, cadence_order, amount_paise, payment_date, bank_file_date,
               flagged_on, refunded_on, rbi_deadline, days_left_when_flagged, days_past_deadline,
               compensation_paise, date_diff('day', payment_date, refunded_on) AS days_to_refund
        FROM recon_refund_clock""",

    # every rule alert, with the model's score beside it
    "fraud_alerts": """
        SELECT a.*, s.fraud_score
        FROM fraud_alerts a
        LEFT JOIN ml_fraud_scores s USING (txn_id)""",

    # What the model ADDS: in the test month, its top picks (as many as the rules
    # raised) that no rule flagged. Together with the rules, this is "rules + model".
    "model_picks": """
        WITH test AS (
            SELECT s.txn_id, s.fraud_score,
                   ROW_NUMBER() OVER (ORDER BY s.fraud_score DESC, s.txn_id) AS score_rank
            FROM ml_fraud_scores s
            WHERE s.is_test_period
        ),
        budget AS (
            SELECT COUNT(*) AS k
            FROM fraud_alerts
            WHERE payment_date >= (SELECT MIN(f.payment_date)
                                   FROM ml_fraud_scores s JOIN int_payment_features f USING (txn_id)
                                   WHERE s.is_test_period)
        )
        SELECT f.txn_id, f.customer_id, f.created_at, f.payment_date, f.payment_method,
               f.merchant_category, f.amount_paise, t.fraud_score, t.score_rank,
               f.is_new_device, f.city_changed, f.payments_last_10min, f.amount_vs_typical,
               f.implied_speed_kmh
        FROM test t
        JOIN int_payment_features f USING (txn_id)
        WHERE t.score_rank <= (SELECT k FROM budget)
          AND t.txn_id NOT IN (SELECT txn_id FROM fraud_alerts)
        ORDER BY t.fraud_score DESC""",
}


def plain(value):
    """numpy / Decimal / Timestamp -> plain Python, so json can write it."""
    if isinstance(value, dict):
        return {str(k): plain(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [plain(v) for v in value]
    if isinstance(value, pd.Timestamp):
        return value.date().isoformat()
    if isinstance(value, (datetime, date)):
        return value.isoformat()
    if hasattr(value, "item"):                     # numpy number
        return value.item()
    if isinstance(value, Decimal):
        return float(value)
    return value


def no_decimals(df: pd.DataFrame) -> pd.DataFrame:
    """DuckDB DECIMAL arrives as Python Decimal objects; charts want plain numbers."""
    for col in df.columns:
        first = df[col].dropna().head(1)
        if len(first) and isinstance(first.iloc[0], Decimal):
            df[col] = df[col].astype(float)
    return df


def scorecard(data_dir, db_path) -> tuple[dict, pd.DataFrame | None]:
    """The evaluate.py results as plain totals, plus the review-budget curve for the fraud page."""
    key = pd.read_csv(Path(data_dir) / "answer_key" / "recon_breaks.csv", dtype={"rrn": str})
    g = grade_recon(key, load_recon_breaks(db_path))
    recon = {k: g[k] for k in ["planted", "reported", "found", "right_type", "right_money",
                               "false_alarms", "recall", "precision"]}
    f = fraud_report(data_dir, db_path)
    fraud = {"first_test_day": f["first_test_day"], "test_payments": f["test_payments"],
             "model_pr_auc": f.get("model_pr_auc")}
    for name in ["rules", "model", "both", "oracle", "budget"]:
        if name in f:
            fraud[name] = f[name]
    return plain({"recon": recon, "fraud": fraud}), f.get("budget_curve")


def export(data_dir="data", db_path="data/payments.duckdb", out_dir=OUT_DIR) -> dict:
    db_path, out_dir = Path(db_path), Path(out_dir)
    if not db_path.exists():
        raise PipelineError(f"{db_path} not found: run `make ingest`, `make transform` and `make fraud-model` first.")
    con = duckdb.connect(str(db_path))     # a plain connection, like dbt's: DuckDB refuses mixed modes in one process
    has_scores = con.execute("SELECT COUNT(*) FROM information_schema.tables "
                             "WHERE table_name = 'ml_fraud_scores'").fetchone()[0]
    if not has_scores:
        con.close()
        raise PipelineError("no ML scores yet: run `make fraud-model` first.")

    out_dir.mkdir(parents=True, exist_ok=True)
    sizes = {}
    for name, sql in QUERIES.items():
        df = no_decimals(con.execute(sql).df())
        path = out_dir / f"{name}.parquet"
        df.to_parquet(path, index=False)
        sizes[name] = (len(df), path.stat().st_size)
    window = con.execute("SELECT MIN(payment_date), MAX(payment_date), COUNT(*) FROM fct_transactions").fetchone()
    as_of = con.execute("SELECT MAX(as_of_date) FROM recon_results").fetchone()[0]
    con.close()

    card, curve = scorecard(data_dir, db_path)
    if curve is not None:                       # net savings by alerts reviewed per day
        path = out_dir / "alert_budget.parquet"
        curve.to_parquet(path, index=False)
        sizes["alert_budget"] = (len(curve), path.stat().st_size)
    summary = {
        "generated_at": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC"),
        "first_day": window[0], "last_day": window[1], "payments": window[2],
        "recon_as_of": as_of,
        "scorecard": card,
    }
    (out_dir / "summary.json").write_text(json.dumps(plain(summary), indent=2))
    return sizes


def main() -> None:
    try:
        sizes = export()
    except PipelineError as e:
        raise SystemExit(str(e))
    for name, (rows, size) in sizes.items():
        print(f"saved {OUT_DIR / name}.parquet  ({rows:,} rows, {size / 1024:,.0f} KB)")
    print(f"saved {OUT_DIR / 'summary.json'}")
    print(f"total {sum(s for _, s in sizes.values()) / 1024 / 1024:.1f} MB: small enough to commit")


if __name__ == "__main__":
    main()
