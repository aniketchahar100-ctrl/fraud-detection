"""Fraud: plant suspicious payments on purpose, plus innocent look-alikes.

Like the recon breaks, this gives Phase 5 something real to catch, and an
answer key (data/answer_key/fraud_labels.csv) to grade it with.

How it works: every payment we touch gets a hidden "sticker" in two extra
columns, `label` (FRAUD or LOOKALIKE) and `pattern`. After IDs are handed
out, the stickers are peeled off into the answer key and REMOVED from the
payments table, so the pipeline can never see them.
"""

from datetime import timedelta

import pandas as pd

UPI_LIMIT_PAISE = 100_000 * 100          # UPI can't go above ₹1,00,000 per payment


def new_device_id(rng) -> str:
    return f"dev_{rng.randint(0, 16**8 - 1):08x}"


def scale_amount(row: dict, low: int, high: int, rng) -> int:
    """Multiply a payment's amount by a random factor, respecting the UPI limit."""
    amount = row["amount_paise"] * rng.randint(low, high)
    if row["payment_method"] == "UPI":
        amount = min(amount, UPI_LIMIT_PAISE)
    return amount


def inject_fraud(cfg: dict, rng, payments: pd.DataFrame, customers: pd.DataFrame,
                 merchants: pd.DataFrame) -> pd.DataFrame:
    rows = payments.to_dict("records")
    for r in rows:
        r["label"], r["pattern"] = None, None            # the hidden sticker, empty for now

    per_10k = len(rows) / 10_000
    used_rows, used_customers = set(), set()             # never touch the same payment/person twice
    home = dict(zip(customers["customer_id"], customers["home_city"]))
    electronics = merchants.loc[merchants["merchant_category"] == "Electronics", "merchant_id"].tolist()

    def pick_row():
        """A random successful payment by a customer we haven't used yet."""
        for _ in range(100_000):
            i = rng.randrange(len(rows))
            r = rows[i]
            if r["status"] == "SUCCESS" and i not in used_rows and r["customer_id"] not in used_customers:
                used_rows.add(i)
                used_customers.add(r["customer_id"])
                return r
        raise RuntimeError("not enough unused payments to plant fraud; generate more data")

    # An index: customer -> their payments, built once instead of searching
    # every row each time we need one customer's history.
    by_customer = {}
    for r in rows:
        by_customer.setdefault(r["customer_id"], []).append(r)

    def customer_payments(customer_id):
        """All of one customer's payments, oldest first."""
        return sorted(by_customer.get(customer_id, []), key=lambda r: r["created_at"])

    def stick(r, label, pattern):
        r["label"], r["pattern"] = label, pattern

    # ---------------------------------------------------------------- FRAUD
    # 1. BURST: a stolen account used fast, 6-10 payments within 10 minutes
    for _ in range(round(cfg["fraud"]["bursts"] * per_10k)):
        seed = pick_row()
        stick(seed, "FRAUD", "burst")
        for _ in range(rng.randint(5, 9)):
            extra = dict(seed)                           # a copy: same customer, phone, city AND sticker
            extra["created_at"] = seed["created_at"] + timedelta(seconds=rng.randint(30, 600))
            extra["merchant_id"] = rng.choice(electronics)   # easy-to-resell goods
            rows.append(extra)

    # 2. UNUSUAL AMOUNT: 8-25x their normal spend, at an electronics shop
    for _ in range(round(cfg["fraud"]["unusual_amount"] * per_10k)):
        r = pick_row()
        r["amount_paise"] = scale_amount(r, 8, 25, rng)
        r["merchant_id"] = rng.choice(electronics)
        stick(r, "FRAUD", "unusual_amount")

    # 3. NEW DEVICE: a phone this customer has never used, once, for a bigger amount
    for _ in range(round(cfg["fraud"]["new_device"] * per_10k)):
        r = pick_row()
        r["device_id"] = new_device_id(rng)              # only THIS payment; the next one is normal again
        r["amount_paise"] = scale_amount(r, 2, 5, rng)
        stick(r, "FRAUD", "new_device")

    # 4. IMPOSSIBLE TRAVEL: another city, 15-60 minutes after their previous payment
    for _ in range(round(cfg["fraud"]["impossible_travel"] * per_10k)):
        r = pick_row()
        earlier = [p for p in customer_payments(r["customer_id"]) if p["created_at"] < r["created_at"]]
        if not earlier:
            continue                                     # no previous payment to "jump" from
        r["created_at"] = earlier[-1]["created_at"] + timedelta(minutes=rng.randint(15, 60))
        r["city"] = rng.choice([c for c in cfg["cities"] if c != home[r["customer_id"]]])
        stick(r, "FRAUD", "impossible_travel")

    # ------------------------------------------------------- LOOK-ALIKES
    # 5. PHONE UPGRADE: new phone from one payment onwards, and it STAYS
    for _ in range(round(cfg["lookalikes"]["phone_upgrade"] * per_10k)):
        r = pick_row()
        phone = new_device_id(rng)
        later = [p for p in customer_payments(r["customer_id"]) if p["created_at"] >= r["created_at"]]
        for p in later:
            p["device_id"] = phone
        stick(r, "LOOKALIKE", "phone_upgrade")

    # 6. REAL TRIP: pays from another city for 1-3 days (travel takes hours, not minutes)
    for _ in range(round(cfg["lookalikes"]["real_trip"] * per_10k)):
        r = pick_row()
        mine = customer_payments(r["customer_id"])
        before = [p for p in mine if p["created_at"] < r["created_at"]]
        if before and r["created_at"] - before[-1]["created_at"] < timedelta(hours=3):
            continue                                     # too soon after a home payment to be a real trip
        trip_city = rng.choice([c for c in cfg["cities"] if c != home[r["customer_id"]]])
        trip_end = r["created_at"] + timedelta(days=rng.randint(1, 3))
        on_trip = [p for p in mine if r["created_at"] <= p["created_at"] <= trip_end]
        after = [p for p in mine if p["created_at"] > trip_end]
        if after and after[0]["created_at"] - on_trip[-1]["created_at"] < timedelta(hours=3):
            continue                                     # back home too soon to be a real trip
        for p in on_trip:
            p["city"] = trip_city
        stick(r, "LOOKALIKE", "real_trip")

    # 7. BIG PURCHASE: one genuine 5-15x purchase, at home, on their usual phone
    for _ in range(round(cfg["lookalikes"]["big_purchase"] * per_10k)):
        r = pick_row()
        r["amount_paise"] = scale_amount(r, 5, 15, rng)
        stick(r, "LOOKALIKE", "big_purchase")

    return pd.DataFrame(rows)


def peel_off_labels(payments: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Split into (payments WITHOUT stickers, answer key)."""
    labelled = payments[payments["label"].notna()]
    answer_key = labelled[["txn_id", "rrn", "customer_id", "label", "pattern"]].reset_index(drop=True)
    clean = payments.drop(columns=["label", "pattern"])
    return clean, answer_key
