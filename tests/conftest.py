"""Shared test helpers. pytest loads this file automatically before any test.

The real config makes 90 days of data (about 40 seconds). Tests use a SMALL
version of the same config so the whole suite stays quick, while every rule
(fees, calendar, refund rates...) is still the real one.
"""

from datetime import date

import pytest

from payments_sim.config import load_config


@pytest.fixture(scope="session")
def small_cfg():
    """Returns a function: small_cfg(days=3, ...) -> a real config, shrunk."""
    def make(days=3, per_day=1000, start=date(2026, 12, 1), customers=2000):
        cfg = load_config()
        cfg.update(start_date=start, num_days=days, payments_per_day=per_day, num_customers=customers)
        return cfg
    return make
