"""Entry point: `uv run payments-sim` (or `make data`).

Builds customers, merchants, payments, refunds and chargebacks from
config/settings.yaml, plus the bank's settlement files and the answer keys,
saves them to data/, and prints a short health check.
"""

import random
from pathlib import Path

import pandas as pd
from faker import Faker

from .breaks import inject_breaks
from .config import load_config
from .customers import make_customers
from .fraud import inject_fraud, peel_off_labels
from .lifecycle import make_chargebacks, make_refunds
from .merchants import make_merchants
from .payments import assign_ids, make_payments
from .settlement import make_settlement, save_bank_files


def generate(cfg: dict) -> dict[str, pd.DataFrame]:
    """Pure function: config in, tables out. No files touched -> easy to test."""
    rng = random.Random(cfg["seed"])   # our own seeded random generator
    Faker.seed(cfg["seed"])
    fake = Faker("en_IN")

    customers = make_customers(cfg, rng, fake)
    merchants = make_merchants(cfg, rng, fake)
    payments = make_payments(cfg, rng, customers, merchants)
    payments = inject_fraud(cfg, rng, payments, customers, merchants)   # adds hidden stickers
    payments = assign_ids(payments)                                     # sort by time, then IDs
    payments, fraud_answer_key = peel_off_labels(payments)              # stickers -> answer key

    fraud_ids = set(fraud_answer_key.loc[fraud_answer_key["label"] == "FRAUD", "txn_id"])
    refunds = make_refunds(cfg, rng, payments, merchants, fraud_ids)
    chargebacks = make_chargebacks(cfg, rng, payments, refunds, fraud_ids)
    check_rrns_unique(payments, refunds)

    correct_bank_file = make_settlement(cfg, payments, refunds, chargebacks)
    settlement, recon_answer_key = inject_breaks(cfg, rng, correct_bank_file, payments)
    return {"customers": customers, "merchants": merchants, "payments": payments,
            "refunds": refunds, "chargebacks": chargebacks,
            "settlement": settlement,                # what the bank SENDS us (with mistakes)
            "recon_answer_key": recon_answer_key,    # the planted mistakes (for grading only)
            "fraud_answer_key": fraud_answer_key}    # the planted fraud (for grading only)


def check_rrns_unique(payments: pd.DataFrame, refunds: pd.DataFrame) -> None:
    """Every payment and refund needs its own RRN; stop loudly if two ever clash."""
    all_rrns = pd.concat([payments["rrn"], refunds["rrn"]])
    if not all_rrns.is_unique:
        raise ValueError("RRN clash between payments/refunds: too many transactions for the 6-digit counter")


def save(tables: dict[str, pd.DataFrame], out_dir: str | Path = "data") -> None:
    out = Path(out_dir)
    out.mkdir(exist_ok=True)

    # The old database belongs to the OLD data: its load_log says those bank files are
    # "already loaded", so the new ones would be silently skipped. Start it fresh.
    old_db = out / "payments.duckdb"
    if old_db.exists():
        old_db.unlink()
        print(f"removed {old_db} (it held the previous data; rebuild it with `make ingest`)")
    for name in ["customers", "merchants", "payments", "refunds", "chargebacks"]:   # OUR records
        df = tables[name]
        if name == "customers":
            df = df.drop(columns=["second_device_id"])  # our records only know the registered phone
        df.to_csv(out / f"{name}.csv", index=False)
        print(f"saved {out / f'{name}.csv'}  ({len(df):,} rows)")
    n_files = save_bank_files(tables["settlement"], out / "bank")  # the BANK's records
    print(f"saved {n_files} bank settlement files in {out / 'bank'}/")

    key_dir = out / "answer_key"                                     # NEVER read by the pipeline
    key_dir.mkdir(exist_ok=True)
    tables["recon_answer_key"].to_csv(key_dir / "recon_breaks.csv", index=False)
    print(f"saved {key_dir / 'recon_breaks.csv'}  ({len(tables['recon_answer_key'])} planted mistakes)")
    tables["fraud_answer_key"].to_csv(key_dir / "fraud_labels.csv", index=False)
    print(f"saved {key_dir / 'fraud_labels.csv'}  ({len(tables['fraud_answer_key'])} labelled payments)")


def health_check(tables: dict[str, pd.DataFrame]) -> None:
    p = tables["payments"]
    ok = p[p["status"] == "SUCCESS"]
    print(f"\npayments: {len(p):,}  from {p['created_at'].min()} to {p['created_at'].max()}")
    print("success rate by method:")
    print(p.groupby("payment_method")["status"].apply(lambda s: round((s == "SUCCESS").mean(), 3)).to_string())
    per_customer = p["customer_id"].value_counts()
    top_10pct = per_customer.head(len(tables["customers"]) // 10).sum()
    print(f"top 10% of customers made {top_10pct / len(p):.0%} of payments")
    print(f"average ticket (successful): ₹{ok['amount_paise'].mean() / 100:,.0f}")

    r, c = tables["refunds"], tables["chargebacks"]
    print(f"\nrefunds: {len(r):,} ({len(r) / len(ok):.2%} of successful payments, "
          f"{r['is_partial'].mean():.0%} partial)")
    print(f"chargebacks: {len(c):,} (reasons: {c['reason'].value_counts().to_dict()})")

    s = tables["settlement"]
    print(f"\nbank file has {len(s):,} rows {s['txn_type'].value_counts().to_dict()}")
    print(f"  gross ₹{s['gross_paise'].sum() / 100:,.2f}, fees ₹{(s['mdr_paise'] + s['gst_paise']).sum() / 100:,.2f}, "
          f"net ₹{s['net_paise'].sum() / 100:,.2f}")
    print("planted recon breaks:")
    print(tables["recon_answer_key"]["break_type"].value_counts().to_string())

    f = tables["fraud_answer_key"]
    fraud = f[f["label"] == "FRAUD"]
    disputed = fraud["txn_id"].isin(c["txn_id"]).mean() if len(fraud) else 0
    print(f"\nplanted fraud: {len(fraud):,} payments ({len(fraud) / len(p):.2%} of all), plus "
          f"{(f['label'] == 'LOOKALIKE').sum():,} innocent look-alikes; "
          f"{disputed:.0%} of fraud has a chargeback so far")
    print(f.groupby(["label", "pattern"]).size().to_string())


def main() -> None:
    cfg = load_config()
    tables = generate(cfg)
    save(tables)
    health_check(tables)


if __name__ == "__main__":
    main()
