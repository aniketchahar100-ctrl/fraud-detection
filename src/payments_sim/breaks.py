"""Recon breaks: plant realistic mistakes in the bank file, and keep an answer key.

Why on purpose? In Phase 4 we write SQL that is supposed to FIND mismatches
between our records and the bank's. To know if that SQL works, we need
mistakes we know about in advance. The answer key (data/answer_key/) is
never read by the pipeline; it is only used to grade it.

Rules:
- Mistakes are planted on SALE rows only (refund and chargeback rows stay correct).
- At most ONE mistake per payment (RRN), so every answer is unambiguous.
"""

import pandas as pd

from .settlement import add_banking_days, settlement_row

KEY_COLUMNS = ["rrn", "break_type", "expected_net_paise", "bank_net_paise", "expected_date", "bank_date"]


def label(row: dict, break_type: str, bank_net=None, bank_date=None) -> dict:
    """One line of the answer key."""
    return {
        "rrn": row["rrn"],
        "break_type": break_type,
        "expected_net_paise": row["net_paise"],      # what the bank SHOULD have paid
        "bank_net_paise": bank_net,                  # what the bank DID pay (None = nothing)
        "expected_date": row["settlement_date"],
        "bank_date": bank_date,
    }


def split_in_two(row: dict, share: float) -> tuple[dict, dict]:
    """Split one sale line into two lines that add up EXACTLY to the original."""
    first, second = dict(row), dict(row)
    for col in ["gross_paise", "mdr_paise", "gst_paise"]:
        first[col] = round(row[col] * share)
        second[col] = row[col] - first[col]          # the remainder, so nothing is lost to rounding
    for part in (first, second):
        part["net_paise"] = part["gross_paise"] - part["mdr_paise"] - part["gst_paise"]
    return first, second


def inject_breaks(cfg: dict, rng, settlement: pd.DataFrame, payments: pd.DataFrame):
    """Return (broken bank file, answer key)."""
    b = cfg["recon_breaks"]
    rows = settlement.to_dict("records")             # list of dicts we can edit
    sales = [i for i, r in enumerate(rows) if r["txn_type"] == "SALE"]
    n = len(sales)

    # Pick which sales get which mistake, with no sale picked twice.
    # A fee mistake needs a sale of at least ₹100, so an extra fee can't exceed the sale itself.
    rng.shuffle(sales)
    big_enough = [i for i in sales if rows[i]["gross_paise"] >= 100_00]
    picks = {"amount_mismatch": set(big_enough[:round(n * b["amount_mismatch"])])}
    remaining = [i for i in sales if i not in picks["amount_mismatch"]]
    start = 0
    for kind in ["missing", "duplicate", "late", "partial"]:
        k = round(n * b[kind])
        picks[kind] = set(remaining[start:start + k])
        start += k

    bank_rows, answer_key = [], []
    for i, row in enumerate(rows):
        if i in picks["missing"]:
            # 1. MISSING: the bank never paid it -> leave it out of the file
            answer_key.append(label(row, "MISSING"))

        elif i in picks["duplicate"]:
            # 2. DUPLICATE: the bank listed it twice -> paid us double by mistake
            bank_rows += [row, dict(row)]
            answer_key.append(label(row, "DUPLICATE", bank_net=2 * row["net_paise"],
                                    bank_date=row["settlement_date"]))

        elif i in picks["amount_mismatch"]:
            # 3. AMOUNT_MISMATCH: the bank deducted an extra ₹1-₹50 fee it shouldn't have
            wrong = dict(row)
            wrong["mdr_paise"] += rng.randint(1, 50) * 100
            wrong["net_paise"] = wrong["gross_paise"] - wrong["mdr_paise"] - wrong["gst_paise"]
            bank_rows.append(wrong)
            answer_key.append(label(row, "AMOUNT_MISMATCH", bank_net=wrong["net_paise"],
                                    bank_date=row["settlement_date"]))

        elif i in picks["late"]:
            # 4. LATE: right amount, but paid 1-3 banking days after it should have been
            late = dict(row)
            late["settlement_date"] = add_banking_days(row["settlement_date"], rng.randint(1, 3), cfg)
            bank_rows.append(late)
            answer_key.append(label(row, "LATE", bank_net=row["net_paise"],
                                    bank_date=late["settlement_date"]))

        elif i in picks["partial"]:
            # 5. PARTIAL: paid in two parts. 60-90% on time, the rest 1-3 banking days later.
            #    Same RRN twice, like a duplicate, but the two parts ADD UP to the right amount.
            first, rest = split_in_two(row, rng.uniform(0.6, 0.9))
            rest["settlement_date"] = add_banking_days(row["settlement_date"], rng.randint(1, 3), cfg)
            bank_rows += [first, rest]
            answer_key.append(label(row, "PARTIAL", bank_net=row["net_paise"],
                                    bank_date=rest["settlement_date"]))

        else:
            bank_rows.append(row)                    # the normal case: bank got it right

    # 6. STATUS_MISMATCH: we marked the payment FAILED (bank timed out), but the
    #    customer WAS debited, so the bank pays us anyway. The #1 real UPI headache.
    timeouts = payments[payments["failure_reason"] == "Bank timeout"].to_dict("records")
    for p in timeouts:
        if rng.random() < b["timeout_actually_paid"]:
            row = settlement_row(p, cfg)
            bank_rows.append(row)
            key = label(row, "STATUS_MISMATCH", bank_net=row["net_paise"], bank_date=row["settlement_date"])
            key["expected_net_paise"] = 0            # our records expected NO money
            answer_key.append(key)

    bank = pd.DataFrame(bank_rows).sort_values(["settlement_date", "txn_datetime"], ignore_index=True)
    key = pd.DataFrame(answer_key, columns=KEY_COLUMNS)                 # columns kept even if empty
    key["bank_net_paise"] = key["bank_net_paise"].astype("Int64")      # whole paise, blank when missing
    return bank, key
