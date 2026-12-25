"""Phase 7: the Dagster pipeline, loaded and run end to end on a small dataset."""

import json
from datetime import date

import dagster as dg
import pytest
from dagster_dbt import DbtCliResource

from payments_sim.definitions import ASSETS, CHECKS, PipelineSettings, dbt_project, defs


def test_definitions_load():
    dg.Definitions.validate_loadable(defs)


def test_lineage_links_python_and_dbt():
    """The raw tables Python loads are exactly the sources dbt reads: one graph, not two."""
    g = defs.resolve_asset_graph()
    assert dg.AssetKey(["raw", "raw_payments"]) in g.get(dg.AssetKey("stg_payments")).parent_keys
    assert dg.AssetKey(["raw", "raw_bank_settlement"]) in g.get(dg.AssetKey("stg_bank_settlement")).parent_keys
    assert dg.AssetKey("ml_fraud_scores") in g.get(dg.AssetKey("dashboard_snapshot")).parent_keys


def test_schedule_runs_every_morning_india_time():
    schedule = defs.resolve_schedule_def("every_morning")
    assert schedule.cron_schedule == "30 6 * * *"
    assert schedule.execution_timezone == "Asia/Kolkata"
    assert schedule.default_status == dg.DefaultScheduleStatus.STOPPED     # nothing runs until you say so


@pytest.fixture(scope="module")
def run(tmp_path_factory):
    """Run EVERY asset and check, as the daily job would, on 5 weeks of small data."""
    folder = tmp_path_factory.mktemp("dagster")
    settings = PipelineSettings(data_dir=str(folder / "data"), dashboard_dir=str(folder / "dashboard"),
                                num_days=35, payments_per_day=600, num_customers=2000,
                                start_date=date(2026, 10, 26).isoformat())
    result = dg.materialize([*ASSETS, *CHECKS], instance=dg.DagsterInstance.ephemeral(),
                            resources={"settings": settings, "dbt": DbtCliResource(project_dir=dbt_project)})
    return result, settings


def test_every_step_succeeds(run):
    result, _ = run
    assert result.success


def test_every_check_passes(run):
    result, _ = run
    checks = result.get_asset_check_evaluations()
    assert len(checks) > 50                                           # dbt tests + our 3 graded checks
    failed = [c.asset_check_key.to_user_string() for c in checks if not c.passed]
    assert not failed, failed


def test_the_dashboard_snapshot_was_published(run):
    _, settings = run
    summary = json.loads((settings.dashboard / "summary.json").read_text())
    assert summary["scorecard"]["recon"]["recall"] == 1.0
    assert summary["payments"] > 0
