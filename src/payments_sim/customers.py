"""Customers: people who pay. Created once, reused for many payments."""

import pandas as pd

from .config import weighted_pick


def make_customers(cfg: dict, rng, fake) -> pd.DataFrame:
    rows = []
    for n in range(1, cfg["num_customers"] + 1):
        activity = rng.paretovariate(cfg["activity_pareto_alpha"])
        rows.append({
            "customer_id": f"C{n:05d}",                          # C00001, C00002, ...
            "customer_name": fake.name(),
            "home_city": rng.choice(cfg["cities"]),
            "bank": weighted_pick(rng, cfg["bank_share"]),
            "device_id": f"dev_{rng.randint(0, 16**8 - 1):08x}",   # their phone
            "payment_method": weighted_pick(rng, cfg["payment_method_mix"]),   # their habit
            "activity": min(activity, cfg["activity_cap"]),      # few heavy users (capped)
            # Some people also pay from a laptop or tablet. Kept in memory only: our
            # customer records (customers.csv) know just the registered phone.
            "second_device_id": (f"dev_{rng.randint(0, 16**8 - 1):08x}"
                                 if rng.random() < cfg["behaviour"]["second_device_share"] else None),
        })
    return pd.DataFrame(rows)
