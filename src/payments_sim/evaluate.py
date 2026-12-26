"""Grade the pipeline against the answer key.   Run: make evaluate

The answer key (data/answer_key/) lists every mistake and every fraud the
simulator planted. The pipeline never sees it. Here, and ONLY here, we compare:

- recall:    of what we planted, how much did the pipeline find?
- precision: of what the pipeline flagged, how much was real?

Reconciliation is graded on type and ₹ amount too. Fraud is graded for the SQL
rules and for the ML model, on the same recent month and the same number of alerts.
"""

from pathlib import Path

import duckdb
import pandas as pd
from sklearn.metrics import average_precision_score

from .config import load_config
from .fraud_model import load_features as load_fraud_features
from .fraud_model import prepare, split_by_time, train


def load_recon_breaks(db_path) -> pd.DataFrame:
    con = duckdb.connect(str(db_path))
    df = con.execute("SELECT * FROM recon_breaks").df()
    con.close()
    return df


def grade_recon(answer_key: pd.DataFrame, breaks: pd.DataFrame) -> dict:
    """Compare planted mistakes with what reconciliation found. Returns the numbers."""
    planted = answer_key.set_index("rrn")
    sale_breaks = breaks[breaks["txn_type"] == "SALE"].set_index("rrn")   # planted only on sales

    found = planted.index.intersection(sale_breaks.index)                  # planted AND reported
    right_type = found[planted.loc[found, "break_type"] == sale_breaks.loc[found, "recon_status"]]
    right_money = right_type[
        planted.loc[right_type, "bank_net_paise"].fillna(0).astype("int64")
        == sale_breaks.loc[right_type, "bank_net_paise"]
    ]
    false_alarms = breaks[~((breaks["txn_type"] == "SALE") & breaks["rrn"].isin(planted.index))]

    per_type = pd.DataFrame({
        "planted": planted["break_type"].value_counts(),
        "found": planted.loc[found, "break_type"].value_counts(),
        "right_type": planted.loc[right_type, "break_type"].value_counts(),
    }).fillna(0).astype(int)
    per_type["recall_pct"] = (100 * per_type["right_type"] / per_type["planted"]).round(1)

    return {
        "planted": len(planted),
        "reported": len(breaks),
        "found": len(found),
        "right_type": len(right_type),
        "right_money": len(right_money),
        "false_alarms": len(false_alarms),
        "recall": len(right_type) / len(planted) if len(planted) else 1.0,
        "precision": len(right_type) / len(breaks) if len(breaks) else 1.0,
        "per_type": per_type,
        "missed": planted.drop(found),
        "wrong_type": planted.loc[found.difference(right_type)],
        "false_alarm_rows": false_alarms,
    }


def print_recon_report(g: dict, breaks: pd.DataFrame) -> None:
    print("RECONCILIATION vs ANSWER KEY")
    print(f"  planted mistakes:      {g['planted']:>7,}")
    print(f"  breaks reported:       {g['reported']:>7,}")
    print(f"  found, right type:     {g['right_type']:>7,}   recall    {g['recall']:.1%}")
    print(f"  false alarms:          {g['false_alarms']:>7,}   precision {g['precision']:.1%}")
    print(f"  right ₹ amount too:    {g['right_money']:>7,}")
    print("\nby break type:")
    print(g["per_type"].sort_values("planted", ascending=False).to_string())

    # When something goes wrong, show examples so you can look them up
    if len(g["missed"]):
        print("\nMISSED (first 5):")
        print(g["missed"].head().to_string())
    if len(g["wrong_type"]):
        print("\nWRONG TYPE (first 5):")
        print(g["wrong_type"].head().to_string())
    if len(g["false_alarm_rows"]):
        print("\nFALSE ALARMS (first 5):")
        print(g["false_alarm_rows"][["recon_key", "recon_status", "difference_paise"]].head().to_string())

    money = (breaks.groupby(["recon_status", "money_direction"])["break_value_paise"]
             .agg(["count", "sum"]).rename(columns={"count": "breaks", "sum": "rupees"}))
    money["rupees"] = (money["rupees"] / 100).map("₹{:,.2f}".format)
    print("\nmoney at stake:")
    print(money.sort_values("breaks", ascending=False).to_string())


# ======================================================================== FRAUD
def grade_alerts(fraud_key: pd.DataFrame, payments: pd.DataFrame, flagged: pd.Series) -> dict:
    """How good is a set of alerts? `payments` = everyone we could have flagged
    (txn_id, amount_paise), `flagged` = True/False for each of them."""
    fraud_ids = set(fraud_key.loc[fraud_key["label"] == "FRAUD", "txn_id"])
    lookalike_ids = set(fraud_key.loc[fraud_key["label"] == "LOOKALIKE", "txn_id"])
    is_fraud = payments["txn_id"].isin(fraud_ids).to_numpy()
    flagged = flagged.to_numpy()
    caught = is_fraud & flagged
    patterns = fraud_key[fraud_key["label"] == "FRAUD"].set_index("txn_id")["pattern"]
    in_scope = patterns[patterns.index.isin(payments["txn_id"])]
    caught_ids = set(payments.loc[caught, "txn_id"])
    return {
        "alerts": int(flagged.sum()),
        "fraud": int(is_fraud.sum()),
        "caught": int(caught.sum()),
        "precision": caught.sum() / flagged.sum() if flagged.sum() else 0.0,
        "recall": caught.sum() / is_fraud.sum() if is_fraud.sum() else 0.0,
        # money: of the rupees stolen, how much did we stop?
        "value_recall": (payments.loc[caught, "amount_paise"].sum()
                         / payments.loc[is_fraud, "amount_paise"].sum()) if is_fraud.sum() else 0.0,
        # innocent look-alikes (new phone, real trip, big purchase) wrongly flagged
        "lookalikes_flagged": int(payments.loc[flagged, "txn_id"].isin(lookalike_ids).sum()),
        "lookalikes": int(payments["txn_id"].isin(lookalike_ids).sum()),
        "recall_by_pattern": (pd.Series(in_scope.index.isin(caught_ids), index=in_scope.index)
                              .groupby(in_scope).mean().round(3).to_dict()),
    }


def top_k(scores: pd.Series, k: int) -> pd.Series:
    """Flag the k highest scores: 'review the riskiest k payments', the same workload as the rules.
    Ties are broken by position (keep="first"), so the result is always the same."""
    flagged = pd.Series(False, index=scores.index)
    flagged[scores.nlargest(k, keep="first").index] = True
    return flagged


def review_cost_per_alert(cfg: dict) -> float:
    """₹ to review one alert: an analyst's cost per minute x minutes per alert."""
    r = cfg["fraud_review"]
    return r["analyst_cost_per_year"] / r["analyst_hours_per_year"] / 60 * r["minutes_per_alert"]


def review_order(test: pd.DataFrame, rule_ids: set, scores: pd.Series) -> pd.DataFrame:
    """The order a fraud team works through payments: rule alerts first (each comes with a reason),
    riskiest first by model score, then the model's next-riskiest picks. Reviewing the first k of
    this order, with k = the "rules + model" alert count, is exactly the "rules + model" setup."""
    t = pd.DataFrame({"txn_id": test["txn_id"].to_numpy(), "amount_paise": test["amount_paise"].to_numpy(),
                      "rule": test["txn_id"].isin(rule_ids).to_numpy(), "score": scores.to_numpy()})
    return t.sort_values(["rule", "score", "txn_id"], ascending=[False, False, True]).reset_index(drop=True)


def alert_budget(order: pd.DataFrame, fraud_ids: set, days: int, cost_per_alert: float,
                 current_alerts: int, minutes_per_alert: float, hours_per_day: float,
                 max_per_day: int = 1500, step: int = 5) -> tuple[dict, pd.DataFrame]:
    """COST-BENEFIT of the review budget. Reviewing the first k payments of `order` stops the fraud
    among them (worth its amount) and costs k reviews. Net savings = ₹ stopped - review cost.
    Returns the current setup, the best budget, a sensitivity check and the curve, all per day."""
    is_fraud = order["txn_id"].isin(fraud_ids).to_numpy()
    stopped = (order["amount_paise"].where(is_fraud, 0).cumsum() / 100).to_numpy()   # ₹ after k reviews
    caught = is_fraud.cumsum()
    total = stopped[-1]
    k = pd.RangeIndex(1, len(order) + 1).to_numpy()

    def at(n: int, cost: float) -> dict:
        s, c = (stopped[n - 1], caught[n - 1]) if n else (0.0, 0)
        return {"alerts": int(n), "alerts_per_day": n / days, "stopped_per_day": s / days,
                "review_cost_per_day": n * cost / days, "net_per_day": (s - n * cost) / days,
                "value_recall": s / total if total else 0.0, "precision": c / n if n else 0.0,
                "analysts": n / days * minutes_per_alert / 60 / hours_per_day}

    def best(cost: float) -> int:
        return int(k[(stopped - k * cost).argmax()])

    curve = pd.DataFrame([at(min(d * days, len(order)), cost_per_alert) for d in range(0, max_per_day + 1, step)])
    curve["alerts_per_day"] = range(0, max_per_day + 1, step)
    result = {
        "cost_per_alert": cost_per_alert, "days": days,
        "minutes_per_alert": minutes_per_alert, "hours_per_day": hours_per_day,
        "current": at(current_alerts, cost_per_alert),
        "best": at(best(cost_per_alert), cost_per_alert),
        # is "review more" still right if reviews cost half, double or four times as much?
        "sensitivity": [{"cost_per_alert": c, **at(best(c), c), "current_net_per_day": at(current_alerts, c)["net_per_day"]}
                        for c in (cost_per_alert / 2, cost_per_alert, cost_per_alert * 2, cost_per_alert * 4)],
    }
    return result, curve


def fraud_report(data_dir, db_path, cfg: dict | None = None) -> dict:
    fraud_key = pd.read_csv(Path(data_dir) / "answer_key" / "fraud_labels.csv")
    con = duckdb.connect(str(db_path))
    df = load_fraud_features(con)
    is_test, first_test_day = split_by_time(df)
    alert_ids = set(con.execute("SELECT txn_id FROM fraud_alerts").df()["txn_id"])
    has_scores = con.execute("SELECT count(*) FROM information_schema.tables "
                             "WHERE table_name = 'ml_fraud_scores'").fetchone()[0] > 0
    scores = (con.execute("SELECT txn_id, fraud_score FROM ml_fraud_scores").df()
              if has_scores else None)
    con.close()

    test = df[is_test].reset_index(drop=True)
    rules = grade_alerts(fraud_key, test, test["txn_id"].isin(alert_ids))
    results = {"first_test_day": first_test_day, "test_payments": len(test), "rules": rules}

    if scores is not None:
        s = test[["txn_id"]].merge(scores, on="txn_id", how="left")["fraud_score"]
        results["model"] = grade_alerts(fraud_key, test, top_k(s, rules["alerts"]))
        # What real teams run: the rules (known patterns, clear reasons) PLUS the model's top picks
        results["both"] = grade_alerts(fraud_key, test,
                                       test["txn_id"].isin(alert_ids) | top_k(s, rules["alerts"]))
        results["model_pr_auc"] = average_precision_score(test["txn_id"].isin(
            fraud_key.loc[fraud_key["label"] == "FRAUD", "txn_id"]), s)

        # The business question: how many alerts a day is it worth paying analysts to review?
        cfg = cfg or load_config()
        days = pd.to_datetime(test["payment_date"]).dt.normalize().nunique()
        review = cfg["fraud_review"]
        results["budget"], results["budget_curve"] = alert_budget(
            review_order(test, alert_ids, s), set(fraud_key.loc[fraud_key["label"] == "FRAUD", "txn_id"]),
            days, review_cost_per_alert(cfg), results["both"]["alerts"],
            review["minutes_per_alert"], review["productive_hours_per_day"])

        # The "perfect labels" comparison: the same model trained on the ANSWER KEY.
        # Impossible in real life; it shows how much the noisy, late dispute labels cost us.
        true_y = df["txn_id"].isin(fraud_key.loc[fraud_key["label"] == "FRAUD", "txn_id"])
        x = prepare(df)
        oracle = train(x[~is_test], true_y[~is_test])
        o = pd.Series(oracle.predict_proba(x[is_test])[:, 1])
        results["oracle"] = grade_alerts(fraud_key, test, top_k(o, rules["alerts"]))
    return results


def print_fraud_report(r: dict) -> None:
    print(f"\nFRAUD DETECTION vs ANSWER KEY  (test month: {r['first_test_day'].date()} onwards, "
          f"{r['test_payments']:,} payments)")
    rows = {"SQL rules": r["rules"]}
    if "model" in r:
        rows["ML model (same no. of alerts)"] = r["model"]
        rows["rules + model together"] = r["both"]
        rows["ML model, perfect labels*"] = r["oracle"]
    table = pd.DataFrame({
        name: {"alerts": g["alerts"], "fraud caught": f"{g['caught']:,} of {g['fraud']:,}",
               "precision": f"{g['precision']:.1%}", "recall": f"{g['recall']:.1%}",
               "₹ recall": f"{g['value_recall']:.1%}",
               "look-alikes flagged": f"{g['lookalikes_flagged']} of {g['lookalikes']}"}
        for name, g in rows.items()}).T
    print(table.to_string())
    print("\nrecall by fraud pattern:")
    print(pd.DataFrame({name: g["recall_by_pattern"] for name, g in rows.items()}).to_string())
    if "model" in r:
        print(f"\nML model PR-AUC: {r['model_pr_auc']:.3f}  (1.0 = perfect ranking; "
              f"random would be {r['rules']['fraud'] / r['test_payments']:.3f})")
        print("* trained on the answer key instead of disputes: impossible in real life,")
        print("  it shows how much the late, incomplete dispute labels cost us.")
        b = r["budget"]
        print(f"\nREVIEW BUDGET (₹{b['cost_per_alert']:.0f} per alert reviewed; net = fraud ₹ stopped - review cost)")
        for name, x in [("today, rules + model", b["current"]), ("best budget", b["best"])]:
            print(f"  {name:21} {x['alerts_per_day']:5.0f} alerts/day  stops {x['value_recall']:.1%} of fraud ₹  "
                  f"net ₹{x['net_per_day']:,.0f}/day  ({x['analysts']:.1f} analysts)")
        print("  if a review cost:  " + "   ".join(f"₹{x['cost_per_alert']:.0f} -> best {x['alerts_per_day']:.0f}/day"
                                               for x in b["sensitivity"]))
    else:
        print("\n(no ML scores yet: run `make fraud-model` to compare the model with the rules)")


def main(data_dir="data", db_path="data/payments.duckdb") -> None:
    if not Path(db_path).exists():
        raise SystemExit(f"{db_path} not found: run `make ingest` and `make transform` first.")
    answer_key = pd.read_csv(Path(data_dir) / "answer_key" / "recon_breaks.csv", dtype={"rrn": str})
    breaks = load_recon_breaks(db_path)
    print_recon_report(grade_recon(answer_key, breaks), breaks)
    print_fraud_report(fraud_report(data_dir, db_path))


if __name__ == "__main__":
    main()
