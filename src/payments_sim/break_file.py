"""Demo: damage one bank file on purpose, to watch the quality checks catch it.

Run:   make break-file DAY=2026-12-03

It overwrites data/bank/SETTLEMENT_<day>.csv with a damaged copy:
  - one row loses its RRN
  - one row's amount is garbled ("12,34.5x")
  - one row has a net amount that doesn't add up
  - one row is for a merchant we don't have (M999)

To get the good file back ("the bank re-sends a corrected file"), run `make data`.
"""

import sys
from datetime import date

import pandas as pd

from .ingest import bank_file_for


def damage(path) -> None:
    df = pd.read_csv(path, dtype=str)                      # read everything as text, like the bank wrote it
    df.loc[0, "RRN"] = ""                                  # missing RRN
    df.loc[1, "NET_AMT"] = "12,34.5x"                      # unreadable amount
    df.loc[2, "NET_AMT"] = "1.00"                          # net no longer = gross - fees
    df.loc[3, "MERCHANT_ID"] = "M999"                      # unknown merchant
    df.to_csv(path, index=False)


def main() -> None:
    day = date.fromisoformat(sys.argv[1])
    path = bank_file_for(day, "data")
    damage(path)
    print(f"damaged {path}: 4 bad rows planted")


if __name__ == "__main__":
    main()
