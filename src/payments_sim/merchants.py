"""Merchants: shops that get paid. Each sells one category."""

import pandas as pd


def make_merchants(cfg: dict, rng, fake) -> pd.DataFrame:
    rows = []
    for n in range(1, cfg["num_merchants"] + 1):
        rows.append({
            "merchant_id": f"M{n:03d}",                          # M001, M002, ...
            "merchant_name": fake.company(),
            "merchant_category": rng.choice(list(cfg["category_price"])),
            "city": rng.choice(cfg["cities"]),
        })
    return pd.DataFrame(rows)
