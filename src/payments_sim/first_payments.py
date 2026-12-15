import math
import random
from datetime import datetime, timedelta

import pandas as pd
from faker import Faker

PAYMENT_METHOD_MIX = {"UPI": 0.80, "CARD": 0.20}

SUCCESS_RATE = {"UPI": 0.91, "CARD": 0.86}
NUM_CUSTOMERS = 2000
NUM_MERCHANTS = 40
CITIES = ["Mumbai", "Delhi", "Bengaluru", "Hyderabad", "Chennai", "Pune", "Kolkata", "Jaipur"]
BANK_SHARE = {"SBI": 0.30, "HDFC": 0.15, "ICICI": 0.12, "Axis": 0.08, "Other": 0.35}

START_DATE = datetime(2026, 12, 1)   # a Tuesday
NUM_DAYS = 7
PAYMENTS_PER_DAY = 1000              # average day; weekdays/weekends adjust it
WEEKDAY_FACTOR = [0.95, 0.95, 0.97, 1.00, 1.05, 1.15, 1.05]   # Mon ... Sun
HOUR_WEIGHTS = [                     # how busy each hour is, 00:00 ... 23:00
    1.0, 0.5, 0.3, 0.2, 0.2, 0.4,    # night: almost nobody pays
    1.0, 2.5, 4.0, 5.0, 5.5, 6.0,    # morning: commute, office, groceries
    6.5, 6.0, 5.5, 5.0, 5.0, 5.5,    # lunch peak, quieter afternoon
    6.5, 7.5, 8.0, 7.0, 5.0, 2.5,    # evening rush: dinner, shopping, recharges
]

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
        "activity": min(random.paretovariate(1.5), 10),  # few heavy users, many light ones (capped)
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

activity = [c["activity"] for c in customers]

rows = []
for d in range(NUM_DAYS):
    day = START_DATE + timedelta(days=d)
    n_payments = round(PAYMENTS_PER_DAY * WEEKDAY_FACTOR[day.weekday()])

    for _ in range(n_payments):
        customer = random.choices(customers, weights=activity)[0]   # heavy users picked more often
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

        hour = random.choices(range(24), weights=HOUR_WEIGHTS)[0]
        created_at = day + timedelta(hours=hour, minutes=random.randint(0, 59), seconds=random.randint(0, 59))

        rows.append({
            "created_at": created_at,
            "customer_id": customer["customer_id"],
            "merchant_id": merchant["merchant_id"],
            "payment_method": payment_method,
            "amount_paise": amount_rupees * 100,
            "status": status,
            "failure_reason": failure_reason,
        })

df = pd.DataFrame(rows).sort_values("created_at", ignore_index=True)
# IDs are handed out in time order, like a real system: pay_000000 is the earliest payment
df.insert(0, "txn_id", [f"pay_{i:06d}" for i in range(len(df))])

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

# ---- Step 6 checks
per_customer = df["customer_id"].value_counts()
top_10pct = per_customer.head(NUM_CUSTOMERS // 10).sum()
print(f"Top 10% of customers made {top_10pct / len(df):.0%} of all payments")
print(df["created_at"].dt.hour.value_counts().sort_index())       # payments per hour
print(df.groupby(df["created_at"].dt.day_name()).size())          # payments per weekday
