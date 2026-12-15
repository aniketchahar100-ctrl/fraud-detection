import math
import random
from datetime import datetime

import pandas as pd
from faker import Faker

PAYMENT_METHOD_MIX = {"UPI": 0.80, "CARD": 0.20}

SUCCESS_RATE = {"UPI": 0.91, "CARD": 0.86}

FAILURE_REASONS = {          # reason: how common it is among failures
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

rows = []
for i in range(1000):
    category = random.choice(list(CATEGORY_PRICE))
    median, spread = CATEGORY_PRICE[category]
    amount_rupees = max(1, round(random.lognormvariate(math.log(median), spread)))

    payment_method = random.choices(
        list(PAYMENT_METHOD_MIX), weights=list(PAYMENT_METHOD_MIX.values())
    )[0]

    status = "SUCCESS" if random.random() < SUCCESS_RATE[payment_method] else "FAILED"

    if status == "FAILED":
        reasons = FAILURE_REASONS[payment_method]
        failure_reason = random.choices(list(reasons.keys()), weights=list(reasons.values()))[0]
    else:
        failure_reason = None

    rows.append({
        "txn_id": f"pay_{i:06d}",
        "created_at": fake.date_time_between(start_date=datetime(2026, 12, 1), end_date=datetime(2026, 12, 2)),
        "customer_name": fake.name(),
        "merchant_category": category,
        "payment_method": payment_method,
        "amount_paise": amount_rupees * 100,
        "status": status,
        "failure_reason": failure_reason,
    })

df = pd.DataFrame(rows)
print(df)
print("Success rate:", (df["status"] == "SUCCESS").mean())
print(df["failure_reason"].value_counts())
print(df.groupby("merchant_category")["amount_paise"].agg(["min", "median", "mean", "max"]) / 100)
print(df.groupby("payment_method")["status"].value_counts(normalize=True))
print(pd.crosstab(df["failure_reason"], df["payment_method"]))
