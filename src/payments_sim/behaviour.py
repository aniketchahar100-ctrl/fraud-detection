"""Normal behaviour that is NOT fraud but can look like it.

Real customers retry a failed payment within a minute, pay from a laptop as
well as their phone, and travel. Without this "noise", every payment from a
new device or another city would be fraud by definition, and fraud detection
would look far better than it ever could on real data.

None of this is labelled: like in real life, it is just what normal looks like.
"""

from collections import defaultdict
from datetime import datetime, timedelta

from .config import weighted_pick


def retries(cfg: dict, rng, attempt: dict, window_end: datetime) -> list[dict]:
    """After a FAILED payment, the customer often tries again a few seconds or minutes later.

    Each retry is a brand-new attempt (it will get its own txn_id and RRN):
    same customer, shop, amount, phone and city, and it can fail again.
    """
    b = cfg["behaviour"]
    tries = []
    while (attempt["status"] == "FAILED"
           and len(tries) < b["max_retries"]
           and rng.random() < b["retry_rate"].get(attempt["failure_reason"], 0.5)):
        again = dict(attempt)
        again["created_at"] = attempt["created_at"] + timedelta(seconds=rng.randint(*b["retry_delay_seconds"]))
        if again["created_at"] >= window_end:
            break                                        # no payments after the simulated window
        method = again["payment_method"]
        if rng.random() < cfg["success_rate"][method]:
            again["status"], again["failure_reason"] = "SUCCESS", None
        else:
            again["status"], again["failure_reason"] = "FAILED", weighted_pick(rng, cfg["failure_reasons"][method])
        tries.append(again)
        attempt = again
    return tries


def add_trips(cfg: dict, rng, rows: list[dict], customers) -> None:
    """Some customers take one trip: for a few days they pay from another city.

    Travel takes hours, so a trip is only kept if there is no home payment
    within `min_travel_hours` before arriving or after coming back.
    Changes `rows` in place.
    """
    b = cfg["behaviour"]
    min_gap = timedelta(hours=b["min_travel_hours"])
    by_customer = defaultdict(list)
    for r in rows:
        by_customer[r["customer_id"]].append(r)

    for customer_id, home in zip(customers["customer_id"], customers["home_city"]):
        if rng.random() >= b["traveller_share"]:
            continue
        mine = sorted(by_customer.get(customer_id, []), key=lambda r: r["created_at"])
        if len(mine) < 2:
            continue
        first = rng.randrange(len(mine))                          # the first payment on the trip
        trip_end = mine[first]["created_at"] + timedelta(days=rng.randint(*b["trip_days"]))
        last = first
        while last + 1 < len(mine) and mine[last + 1]["created_at"] <= trip_end:
            last += 1
        if first > 0 and mine[first]["created_at"] - mine[first - 1]["created_at"] < min_gap:
            continue                                              # paid at home too recently to have travelled
        if last + 1 < len(mine) and mine[last + 1]["created_at"] - mine[last]["created_at"] < min_gap:
            continue                                              # back home too soon after the last trip payment
        city = rng.choice([c for c in cfg["cities"] if c != home])
        for p in mine[first:last + 1]:
            p["city"] = city


def add_location_errors(cfg: dict, rng, rows: list[dict]) -> None:
    """A payment's city comes from the phone's IP address or GPS, and that is sometimes
    wrong: mobile networks route traffic through gateways in other cities. A few
    payments get a wrong city, so a customer can SEEM to jump cities in minutes."""
    rate = cfg["behaviour"]["location_error_rate"]
    for r in rows:
        if rng.random() < rate:
            r["city"] = rng.choice([c for c in cfg["cities"] if c != r["city"]])
