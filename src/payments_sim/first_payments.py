import math
import random
from datetime import datetime

import pandas as pd
from faker import Faker

PAYMENT_METHOD_MIX = {"UPI": 0.80, "CARD": 0.20}

SUCCESS_RATE = {"UPI": 0.91, "CARD": 0.86}
NUM_CUSTOMERS = 200
NUM_MERCHANTS = 40
CITIES = ["Mumbai", "Delhi", "Bengaluru", "Hyderabad", "Chennai", "Pune", "Kolkata", "Jaipur"]
BANK_SHARE = {"SBI": 0.30, "HDFC": 0.15, "ICICI": 0.12, "Axis": 0.08, "Other": 0.35}

FAILURE_REASONS = {
    "UPI": {
        "Insufficient funds": 0.40,
        "Wrong UPI PIN": 0.30,
        "Collect request expired": 0.15,
        "Bank timeout": 0.15,
    },
    "CARD": {
        "OTP not completed": 0.50,
        "Insufficient funds": 0.25,
        "Do not honour": 0.15,
        "Expired card": 0.10,
    },
}

CATEGORY_PRICE = {        # rupees: (typical/median amount, spread)
    "Groceries": (400, 0.7),
    "Electronics": (2500, 1.1),     # mostly accessories, rare laptops
    "Fashion": (900, 0.7),
    "Entertainment": (350, 0.5),
}

random.seed(42)          # same seed -> same "random" data every run
Faker.seed(42)
fake = Faker("en_IN")    # Indian names

# ---- customers: created once, then reused for many payments
customers = []
for n in range(1, NUM_CUSTOMERS + 1):
    customers.append({
        "customer_id": f"C{n:04d}",                      # C0001, C0002, ...
        "customer_name": fake.name(),
        "home_city": random.choice(CITIES),
        "bank": random.choices(list(BANK_SHARE), weights=list(BANK_SHARE.values()))[0],
        "device_id": f"dev_{random.randint(0, 16**8 - 1):08x}",   # their phone
        "payment_method": random.choices(
            list(PAYMENT_METHOD_MIX), weights=list(PAYMENT_METHOD_MIX.values())
        )[0],                                            # each person has a habit
    })

# ---- merchants: shops that get paid
merchants = []
for n in range(1, NUM_MERCHANTS + 1):
    merchants.append({
        "merchant_id": f"M{n:03d}",                      # M001, M002, ...
        "merchant_name": fake.company(),
        "merchant_category": random.choice(list(CATEGORY_PRICE)),
        "city": random.choice(CITIES),
    })

rows = []
for i in range(1000):
    customer = random.choice(customers)
    merchant = random.choice(merchants)
    category = merchant["merchant_category"]          # a shop sells one category
    payment_method = customer["payment_method"]       # the person's habit
    median, spread = CATEGORY_PRICE[category]
    amount_rupees = max(1, round(random.lognormvariate(math.log(median), spread)))

    status = "SUCCESS" if random.random() < SUCCESS_RATE[payment_method] else "FAILED"

    if status == "FAILED":
        reasons = FAILURE_REASONS[payment_method]
        failure_reason = random.choices(list(reasons.keys()), weights=list(reasons.values()))[0]
    else:
        failure_reason = None

    rows.append({
        "txn_id": f"pay_{i:06d}",
        "created_at": fake.date_time_between(start_date=datetime(2026, 12, 1), end_date=datetime(2026, 12, 2)),
        "customer_id": customer["customer_id"],
        "merchant_id": merchant["merchant_id"],
        "payment_method": payment_method,
        "amount_paise": amount_rupees * 100,
        "status": status,
        "failure_reason": failure_reason,
    })

df = pd.DataFrame(rows)

customers_df = pd.DataFrame(customers)
merchants_df = pd.DataFrame(merchants)

# like SQL: JOIN merchants USING (merchant_id), to bring the category back
df = df.merge(merchants_df[["merchant_id", "merchant_category"]], on="merchant_id")

print(customers_df.head())
print(merchants_df.head())
print(df)
print("Success rate:", (df["status"] == "SUCCESS").mean())
print(df["failure_reason"].value_counts())
print(df.groupby("merchant_category")["amount_paise"].agg(["min", "median", "mean", "max"]) / 100)
print(df.groupby("payment_method")["status"].value_counts(normalize=True))
print(pd.crosstab(df["failure_reason"], df["payment_method"]))
print(df["customer_id"].value_counts().describe())   # payments per customer
