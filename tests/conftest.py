"""Shared test helpers. pytest loads this file automatically before any test.

The real config makes 90 days of data (about 40 seconds). Tests use a SMALL
version of the same config so the whole suite stays quick, while every rule
(fees, calendar, refund rates...) is still the real one.
"""

import os
from datetime import date
from pathlib import Path

import duckdb
import pytest
from dbt.cli.main import dbtRunner

from payments_sim.config import load_config
from payments_sim.generate import generate, save
from payments_sim.ingest import load_raw

DBT_DIR = Path(__file__).resolve().parents[1] / "dbt"


@pytest.fixture(scope="session")
def small_cfg():
    """Returns a function: small_cfg(days=3, ...) -> a real config, shrunk."""
    def make(days=3, per_day=1000, start=date(2026, 12, 1), customers=2000):
        cfg = load_config()
        cfg.update(start_date=start, num_days=days, payments_per_day=per_day, num_customers=customers)
        return cfg
    return make


@pytest.fixture(scope="session")
def warehouse():
    """Returns a function: warehouse(folder, tables) -> a DuckDB connection after `dbt build`."""
    def build(folder: Path, tables: dict, bank_days: list[date] | None = None):
        """Save the data, load it (all bank files, or only `bank_days`), run `dbt build`."""
        save(tables, folder)
        db = folder / "test.duckdb"
        if bank_days is None:
            load_raw(folder, db)
        for day in bank_days or []:
            load_raw(folder, db, day=day)                   # one morning at a time

        os.environ["PAYMENTS_DB"] = str(db)                 # point dbt at the TEST database
        result = dbtRunner().invoke([
            "build", "--quiet",
            "--project-dir", str(DBT_DIR), "--profiles-dir", str(DBT_DIR),
            "--target-path", str(folder / "target"), "--log-path", str(folder / "logs"),
        ])
        del os.environ["PAYMENTS_DB"]
        assert result.success, "dbt build failed: a model or a dbt test broke"
        return duckdb.connect(str(db))      # same settings as dbt's own open connection (else DuckDB refuses)
    return build


@pytest.fixture(scope="session")
def built(tmp_path_factory, small_cfg, warehouse):
    """The main end-to-end warehouse, built once and shared by every test file.
    5 weeks over Diwali: festival spikes, a bank holiday, refunds, chargebacks, fraud,
    and enough fraud disputes in the first weeks for the model to learn from."""
    tables = generate(small_cfg(days=35, per_day=600, start=date(2026, 10, 26)))
    folder = tmp_path_factory.mktemp("e2e")
    con = warehouse(folder, tables)
    yield {"con": con, "tables": tables, "folder": folder, "db": folder / "test.duckdb"}
    con.close()
