"""The pipeline keeps its OWN copy of the bank's rules (dbt/seeds/), separate from
the simulator's config. These tests fail if the two ever drift apart, e.g. when
NPCI switches the UPI fee on and only one of them gets updated."""

import csv
from pathlib import Path

import pytest
import yaml

from payments_sim.config import load_config

DBT = Path(__file__).resolve().parents[1] / "dbt"


@pytest.fixture(scope="module")
def cfg():
    return load_config()


def rate_card():
    with open(DBT / "seeds" / "fee_rate_card.csv") as f:
        return {row["channel"]: row for row in csv.DictReader(f)}


def test_card_fee_matches(cfg):
    card = rate_card()["CARD"]
    assert float(card["mdr_rate"]) == cfg["fees"]["card_mdr"]
    assert float(card["gst_rate"]) == cfg["fees"]["gst_rate"]
    assert int(card["settlement_lag_days"]) == cfg["settlement"]["lag_days"]["CARD"]


def test_upi_fee_matches(cfg):
    upi, f = rate_card()["UPI"], cfg["fees"]
    expected_rate = f["upi_mdr"] if f["upi_mdr_live"] else 0.0        # 0 while NPCI's MDR is postponed
    assert float(upi["mdr_rate"]) == expected_rate
    assert int(upi["free_up_to_paise"]) == f["upi_free_up_to"] * 100
    assert int(upi["mdr_cap_paise"]) == f["upi_mdr_cap"] * 100
    assert float(upi["gst_rate"]) == f["gst_rate"]
    assert int(upi["settlement_lag_days"]) == cfg["settlement"]["lag_days"]["UPI"]


def test_bank_holidays_match(cfg):
    with open(DBT / "seeds" / "bank_holidays.csv") as f:
        seeded = {row["holiday_date"] for row in csv.DictReader(f)}
    assert seeded == {str(d) for d in cfg["settlement"]["bank_holidays"]}


def test_calendar_rules_match(cfg):
    """int_banking_calendar.sql hard-codes 'closed on Sundays and 2nd/4th Saturdays'."""
    s = cfg["settlement"]
    assert s["closed_weekdays"] == [6] and s["second_fourth_saturday_closed"] is True
    dbt_vars = yaml.safe_load(open(DBT / "dbt_project.yml"))["vars"]
    assert dbt_vars["chargeback_lag_days"] == s["chargeback_lag_days"]


def test_city_coordinates_cover_every_city(cfg):
    with open(DBT / "seeds" / "city_coordinates.csv") as f:
        cities = {row["city"] for row in csv.DictReader(f)}
    assert cities == set(cfg["cities"])

