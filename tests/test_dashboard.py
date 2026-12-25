"""Phase 6: the export snapshot and every dashboard page, run headless.

AppTest runs the real Streamlit pages in this process (no browser), so a page that
crashes, or a number that disagrees with the pipeline, fails here before it ships.
"""

import json
import os
from pathlib import Path

import pandas as pd
import pytest
from streamlit.testing.v1 import AppTest

from payments_sim.export import QUERIES, export
from payments_sim.fraud_model import run as run_fraud_model

APP = str(Path(__file__).resolve().parents[1] / "dashboard" / "app.py")
PAGES = ["views/overview.py", "views/reconciliation.py", "views/fraud.py", "views/about.py"]


@pytest.fixture(scope="module")
def snapshot(built, tmp_path_factory):
    """Score the test warehouse, export its snapshot, point the dashboard at it."""
    run_fraud_model(built["con"])
    out = tmp_path_factory.mktemp("dashboard_data")
    export(data_dir=built["folder"], db_path=built["db"], out_dir=out)
    os.environ["DASHBOARD_DATA"] = str(out)          # read by dashboard/shared.py at import
    yield out
    del os.environ["DASHBOARD_DATA"]


@pytest.fixture
def app(snapshot):
    at = AppTest.from_file(APP, default_timeout=60)
    at.run()
    return at


# ---------------------------------------------------------------- the snapshot
def test_snapshot_has_every_table_and_is_small(snapshot):
    for name in QUERIES:
        assert (snapshot / f"{name}.parquet").exists(), name
    total = sum(p.stat().st_size for p in snapshot.iterdir())
    assert total < 5 * 1024 * 1024                    # small enough to commit to git


def test_snapshot_never_carries_per_payment_answers(snapshot):
    """Only the scorecard's totals leave the pipeline, never which payment was fraud."""
    for name in QUERIES:
        cols = set(pd.read_parquet(snapshot / f"{name}.parquet").columns)
        assert not cols & {"label", "pattern", "break_type_planted"}, name


def test_snapshot_numbers_agree_with_each_other(snapshot, built):
    s = json.loads((snapshot / "summary.json").read_text())
    fraud = s["scorecard"]["fraud"]
    picks = pd.read_parquet(snapshot / "model_picks.parquet")
    assert len(picks) == fraud["both"]["alerts"] - fraud["rules"]["alerts"]   # rules + model = rules + picks
    breaks = pd.read_parquet(snapshot / "recon_breaks.parquet")
    assert len(breaks) == s["scorecard"]["recon"]["reported"]
    assert s["payments"] == len(built["tables"]["payments"])


# ---------------------------------------------------------------- the pages
@pytest.mark.parametrize("page", PAGES)
def test_every_page_runs(app, page):
    app.switch_page(page)
    app.run()
    assert not app.exception, [e.value for e in app.exception]


def test_overview_totals_match_the_pipeline(app, built):
    metrics = {m.label: m.value for m in app.metric}
    assert metrics["Payment attempts"] == f"{len(built['tables']['payments']):,}"
    assert metrics["Chargebacks"] == f"{len(built['tables']['chargebacks']):,}"


def test_date_filter_narrows_the_overview(app):
    before = {m.label: m.value for m in app.metric}["Payment attempts"]
    lo, hi = app.slider[0].value
    app.slider[0].set_value((lo, lo)).run()          # a single day
    assert not app.exception
    after = {m.label: m.value for m in app.metric}["Payment attempts"]
    assert int(after.replace(",", "")) < int(before.replace(",", ""))


def test_recon_page_counts_every_break(app, snapshot):
    app.switch_page("views/reconciliation.py")
    app.run()
    breaks = len(pd.read_parquet(snapshot / "recon_breaks.parquet"))
    assert {m.label: m.value for m in app.metric}["Breaks to resolve"] == f"{breaks:,}"


def test_recon_queue_filter(app):
    app.switch_page("views/reconciliation.py")
    app.run()
    app.multiselect[0].set_value(["Paid twice"]).run()
    assert not app.exception
    assert any("breaks," in c.value for c in app.caption)
    table = app.dataframe[-1].value
    assert len(table) > 0 and set(table["Break"]) == {"Paid twice"}
