"""Entry point: `uv run payments-sim` (or `make data`).

Builds customers, merchants and payments from config/settings.yaml,
saves them to data/, and prints a short health check.
"""

import random
from pathlib import Path

import pandas as pd
from faker import Faker

from .breaks import inject_breaks
from .config import load_config
from .customers import make_customers
from .merchants import make_merchants
from .payments import make_payments
from .settlement import make_settlement, save_bank_files


def generate(cfg: dict) -> dict[str, pd.DataFrame]:
    """Pure function: config in, tables out. No files touched -> easy to test."""
    rng = random.Random(cfg["seed"])   # our own seeded random generator
    Faker.seed(cfg["seed"])
    fake = Faker("en_IN")

    customers = make_customers(cfg, rng, fake)
    merchants = make_merchants(cfg, rng, fake)
    payments = make_payments(cfg, rng, customers, merchants)
    correct_bank_file = make_settlement(cfg, payments)
    settlement, recon_answer_key = inject_breaks(cfg, rng, correct_bank_file, payments)
    return {"customers": customers, "merchants": merchants, "payments": payments,
            "settlement": settlement,                # what the bank SENDS us (with mistakes)
            "recon_answer_key": recon_answer_key}    # the planted mistakes (for grading only)


def save(tables: dict[str, pd.DataFrame], out_dir: str | Path = "data") -> None:
    out = Path(out_dir)
    out.mkdir(exist_ok=True)
    for name in ["customers", "merchants", "payments"]:        # OUR records
        df = tables[name]
        df.to_csv(out / f"{name}.csv", index=False)
        print(f"saved {out / f'{name}.csv'}  ({len(df):,} rows)")
    n_files = save_bank_files(tables["settlement"], out / "bank")  # the BANK's records
    print(f"saved {n_files} bank settlement files in {out / 'bank'}/")

    key_dir = out / "answer_key"                                     # NEVER read by the pipeline
    key_dir.mkdir(exist_ok=True)
    tables["recon_answer_key"].to_csv(key_dir / "recon_breaks.csv", index=False)
    print(f"saved {key_dir / 'recon_breaks.csv'}  ({len(tables['recon_answer_key'])} planted mistakes)")


def health_check(tables: dict[str, pd.DataFrame]) -> None:
    p = tables["payments"]
    print(f"\npayments: {len(p):,}  from {p['created_at'].min()} to {p['created_at'].max()}")
    print("success rate by method:")
    print(p.groupby("payment_method")["status"].apply(lambda s: round((s == "SUCCESS").mean(), 3)))
    per_customer = p["customer_id"].value_counts()
    top_10pct = per_customer.head(len(tables["customers"]) // 10).sum()
    print(f"top 10% of customers made {top_10pct / len(p):.0%} of payments")

    s = tables["settlement"]
    print(f"\nbank file has {len(s):,} rows: gross ₹{s['gross_paise'].sum() / 100:,.2f}, "
          f"fees ₹{(s['mdr_paise'] + s['gst_paise']).sum() / 100:,.2f}, "
          f"net ₹{s['net_paise'].sum() / 100:,.2f}")
    print("planted recon breaks:")
    print(tables["recon_answer_key"]["break_type"].value_counts().to_string())


def main() -> None:
    cfg = load_config()
    tables = generate(cfg)
    save(tables)
    health_check(tables)


if __name__ == "__main__":
    main()
