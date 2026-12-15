import math
import random
from datetime import datetime

import pandas as pd
from faker import Faker

random.seed(42)          
Faker.seed(42)
fake = Faker("en_IN")    
CATEGORY_PRICE = {       
    "Groceries": (400, 0.7),
    "Electronics": (2500, 1.1),     
    "Fashion": (900, 0.7),
    "Entertainment": (350, 0.5),
}

rows = []
for i in range(1000):
    category = random.choice(list(CATEGORY_PRICE))
    median, spread = CATEGORY_PRICE[category]
    amount_rupees = max(1, round(random.lognormvariate(math.log(median), spread)))
    
    status = "SUCCESS" if random.random() < 0.9 else "FAILED"

    if status == "FAILED":
        failure_reason = random.choice(["Insufficient Funds", "Invalid Card Details", "Network Error"])   
    else:
        failure_reason = None

    rows.append({
        "txn_id": f"pay_{i:06d}",
        "created_at": fake.date_time_between(start_date=datetime(2026, 12, 1), end_date=datetime(2026, 12, 2)),
        "customer_name": fake.name(),
        "merchant_category": category,
        "amount_paise": amount_rupees * 100,
        "status": status,
        "failure_reason": failure_reason,
    })

df = pd.DataFrame(rows)
print(df)
print("Success rate:", (df["status"] == "SUCCESS").mean())
print(df["failure_reason"].value_counts()) 
print(df.groupby("merchant_category")["amount_paise"].agg(["min", "median", "max"]) / 100)
print(df.groupby("merchant_category")["amount_paise"].agg(["min", "median", "mean", "max"]) / 100)