"""The bank's settlement file: what the bank actually paid us, and when.

Built from our successful payments, then written in the BANK's own format
(rupees with 2 decimals, DD-MM-YYYY dates), one file per settlement day,
exactly like a real bank sends it.
"""

import math
from datetime import date, timedelta
from pathlib import Path

import pandas as pd


# ---------------------------------------------------------------- calendar
def is_banking_day(d: date, cfg: dict) -> bool:
    """Banks don't pay out on Sundays, 2nd/4th Saturdays or holidays."""
    s = cfg["settlement"]
    if d.weekday() in s["closed_weekdays"]:
        return False
    if d in s["bank_holidays"]:
        return False
    nth_saturday = (d.day - 1) // 7 + 1          # 1st, 2nd, 3rd ... Saturday of the month
    if s["second_fourth_saturday_closed"] and d.weekday() == 5 and nth_saturday in (2, 4):
        return False
    return True


def add_banking_days(d: date, n: int, cfg: dict) -> date:
    """Move forward n banking days, skipping closed days. Fri + 1 -> Mon."""
    while n > 0:
        d = d + timedelta(days=1)
        if is_banking_day(d, cfg):
            n = n - 1
    return d


# ---------------------------------------------------------------- fees
def round_half_up(x: float) -> int:
    """12.5 -> 13. (Python's round() gives 12, which would cause 1-paisa recon mismatches.)"""
    return math.floor(x + 0.5)


def bank_fee_paise(amount_paise: int, method: str, cfg: dict) -> tuple[int, int]:
    """Return (mdr_paise, gst_paise) the bank deducts from one payment."""
    f = cfg["fees"]
    if method == "UPI":
        if not f["upi_mdr_live"]:
            mdr = 0                                               # UPI MDR not in force (postponed by NPCI)
        elif amount_paise <= f["upi_free_up_to"] * 100:
            mdr = 0                                               # small UPI payments are free
        else:
            mdr = min(amount_paise * f["upi_mdr"], f["upi_mdr_cap"] * 100)
    else:  # CARD
        mdr = amount_paise * f["card_mdr"]

    mdr = round_half_up(mdr)
    gst = round_half_up(mdr * f["gst_rate"])                      # tax on the fee, not the payment
    return mdr, gst


# ---------------------------------------------------------------- the file
def settlement_row(p: dict, cfg: dict) -> dict:
    """One SALE line of the bank file: the bank pays us for one payment, minus its fee."""
    mdr, gst = bank_fee_paise(p["amount_paise"], p["payment_method"], cfg)
    lag = cfg["settlement"]["lag_days"][p["payment_method"]]
    return {
        "settlement_date": add_banking_days(p["created_at"].date(), lag, cfg),
        "txn_type": "SALE",
        "rrn": p["rrn"],
        "merchant_id": p["merchant_id"],
        "txn_datetime": p["created_at"],
        "channel": p["payment_method"],
        "gross_paise": p["amount_paise"],
        "mdr_paise": mdr,
        "gst_paise": gst,
        "net_paise": p["amount_paise"] - mdr - gst,           # what actually lands in our account
    }


def money_back_row(txn_type: str, rrn: str, when, amount_paise: int, original: dict, lag: int, cfg: dict) -> dict:
    """A REFUND or CHARGEBACK line: the bank takes money BACK, so amounts are negative.
    The fee on the original sale is not returned, so MDR and GST are 0 here."""
    return {
        "settlement_date": add_banking_days(when.date(), lag, cfg),
        "txn_type": txn_type,
        "rrn": rrn,
        "merchant_id": original["merchant_id"],
        "txn_datetime": when,
        "channel": original["payment_method"],
        "gross_paise": -amount_paise,
        "mdr_paise": 0,
        "gst_paise": 0,
        "net_paise": -amount_paise,
    }


def make_settlement(cfg: dict, payments: pd.DataFrame, refunds: pd.DataFrame,
                    chargebacks: pd.DataFrame) -> pd.DataFrame:
    """The CORRECT bank file: every sale paid on time with the right fee, every
    refund and chargeback taken back on time."""
    successful = payments[payments["status"] == "SUCCESS"]       # failed = no money moved
    rows = [settlement_row(p, cfg) for p in successful.to_dict("records")]

    by_txn = payments.set_index("txn_id").to_dict("index")       # look up the original payment
    for r in refunds.to_dict("records"):
        original = by_txn[r["txn_id"]]
        lag = cfg["settlement"]["lag_days"][original["payment_method"]]
        rows.append(money_back_row("REFUND", r["rrn"], r["created_at"], r["amount_paise"], original, lag, cfg))
    for c in chargebacks.to_dict("records"):
        original = by_txn[c["txn_id"]]
        lag = cfg["settlement"]["chargeback_lag_days"]
        rows.append(money_back_row("CHARGEBACK", c["rrn"], c["raised_at"], c["amount_paise"], original, lag, cfg))

    return pd.DataFrame(rows).sort_values(["settlement_date", "txn_datetime"], ignore_index=True)


def to_bank_format(df: pd.DataFrame) -> pd.DataFrame:
    """Re-shape into how a bank writes its file: rupees, DD-MM-YYYY, CAPS headers."""
    def rupees(paise):
        return (paise / 100).map("{:.2f}".format)                # 97876 -> "978.76"

    return pd.DataFrame({
        "SETTLEMENT_DATE": pd.to_datetime(df["settlement_date"]).dt.strftime("%d-%m-%Y"),
        "TXN_TYPE": df["txn_type"],                              # SALE, REFUND or CHARGEBACK
        "RRN": df["rrn"],
        "MERCHANT_ID": df["merchant_id"],
        "TXN_DATETIME": df["txn_datetime"].dt.strftime("%d-%m-%Y %H:%M:%S"),
        "CHANNEL": df["channel"],
        "GROSS_AMT": rupees(df["gross_paise"]),
        "MDR_AMT": rupees(df["mdr_paise"]),
        "GST_AMT": rupees(df["gst_paise"]),
        "NET_AMT": rupees(df["net_paise"]),
    })


def save_bank_files(df: pd.DataFrame, out_dir: str | Path = "data/bank") -> int:
    """One CSV per settlement day: data/bank/SETTLEMENT_20261202.csv, ..."""
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    for old_file in out.glob("SETTLEMENT_*.csv"):     # files from an earlier run must not linger
        old_file.unlink()
    for day, part in df.groupby("settlement_date"):
        to_bank_format(part).to_csv(out / f"SETTLEMENT_{day:%Y%m%d}.csv", index=False)
    return df["settlement_date"].nunique()
