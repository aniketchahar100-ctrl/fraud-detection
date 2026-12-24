"""Grade the pipeline against the answer key.   Run: make evaluate

The answer key (data/answer_key/) lists every mistake the simulator planted.
The pipeline never sees it. Here, and ONLY here, we compare the two:

- recall:    of the breaks we planted, how many did reconciliation find?
- precision: of the breaks reconciliation reported, how many were real?
- type:      did it give each break the RIGHT label (DUPLICATE vs PARTIAL...)?
- money:     does its ₹ amount agree with the answer key?
"""

from pathlib import Path

import duckdb
import pandas as pd


def load_recon_breaks(db_path) -> pd.DataFrame:
    con = duckdb.connect(str(db_path), read_only=True)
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


def main(data_dir="data", db_path="data/payments.duckdb") -> None:
    if not Path(db_path).exists():
        raise SystemExit(f"{db_path} not found: run `make ingest` and `make transform` first.")
    answer_key = pd.read_csv(Path(data_dir) / "answer_key" / "recon_breaks.csv", dtype={"rrn": str})
    breaks = load_recon_breaks(db_path)
    print_recon_report(grade_recon(answer_key, breaks), breaks)


if __name__ == "__main__":
    main()
