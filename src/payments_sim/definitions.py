"""Dagster: the whole pipeline as a graph of ASSETS, run on a schedule.   Run: make orchestrate

An asset is something the pipeline produces: the simulated files, a raw table, a dbt
model, the model's fraud scores, the dashboard snapshot. Each asset says what it is
built FROM, so Dagster can draw the lineage, run things in the right order, re-run
only what changed, and keep every run's logs, numbers and checks in one web page
(http://localhost:3000). Each dbt model is its own asset, and each dbt test shows up
as a check on it.

    simulated_data -> raw tables -> dbt (staging, intermediate, marts)
                                       -> ml_fraud_scores -> dashboard_snapshot

The step functions are the same ones `make` runs; Dagster only orchestrates them.
"""

import json
import os
from contextlib import contextmanager
from datetime import date
from pathlib import Path

import dagster as dg
import duckdb
import pandas as pd
from dagster_dbt import DagsterDbtTranslator, DbtCliResource, DbtProject, dbt_assets
from sklearn.metrics import average_precision_score

from .config import PROJECT_ROOT, load_config
from .evaluate import grade_recon
from .export import export
from .fraud_model import load_features, split_by_time
from .fraud_model import run as run_fraud_model
from .generate import generate, save
from .ingest import OUR_TABLES, load_raw

DBT_DIR = PROJECT_ROOT / "dbt"
RAW_TABLES = [*OUR_TABLES, "raw_bank_settlement"]


# ------------------------------------------------------------------ settings
class PipelineSettings(dg.ConfigurableResource):
    """Where the pipeline reads and writes, and how much to simulate.
    The defaults are the real 90-day run; tests pass a small, throwaway version."""

    data_dir: str = "data"
    dashboard_dir: str = "dashboard/data"
    num_days: int | None = None           # None = use config/settings.yaml
    payments_per_day: int | None = None
    num_customers: int | None = None
    start_date: str | None = None         # e.g. "2026-10-26"

    def folder(self, path: str) -> Path:
        p = Path(path)
        return p if p.is_absolute() else PROJECT_ROOT / p

    @property
    def data(self) -> Path:
        return self.folder(self.data_dir)

    @property
    def db(self) -> Path:
        return self.data / "payments.duckdb"

    @property
    def dashboard(self) -> Path:
        return self.folder(self.dashboard_dir)

    def config(self) -> dict:
        cfg = load_config()
        for key in ["num_days", "payments_per_day", "num_customers"]:
            if getattr(self, key) is not None:
                cfg[key] = getattr(self, key)
        if self.start_date:
            cfg["start_date"] = date.fromisoformat(self.start_date)
        return cfg


@contextmanager
def payments_db(path: Path):
    """Point dbt at this database (profiles.yml reads PAYMENTS_DB), then put things back."""
    before = os.environ.get("PAYMENTS_DB")
    os.environ["PAYMENTS_DB"] = str(path)
    try:
        yield
    finally:
        if before is None:
            os.environ.pop("PAYMENTS_DB", None)
        else:
            os.environ["PAYMENTS_DB"] = before


# ------------------------------------------------------------------ 1. simulate
@dg.asset(group_name="simulate", kinds={"python"})
def simulated_data(settings: PipelineSettings) -> dg.MaterializeResult:
    """Synthetic payments, refunds and chargebacks, the bank's daily settlement files,
    and the hidden answer key of planted mistakes and fraud."""
    tables = generate(settings.config())
    save(tables, settings.data)
    key = tables["fraud_answer_key"]
    return dg.MaterializeResult(metadata={
        "payments": len(tables["payments"]),
        "refunds": len(tables["refunds"]),
        "chargebacks": len(tables["chargebacks"]),
        "bank_lines": len(tables["settlement"]),
        "planted_recon_breaks": len(tables["recon_answer_key"]),
        "planted_fraud": int((key["label"] == "FRAUD").sum()),
    })


# ------------------------------------------------------------------ 2. ingest
@dg.multi_asset(
    specs=[dg.AssetSpec(["raw", t], deps=[simulated_data], group_name="ingest", kinds={"duckdb"},
                        description=f"{t}, loaded into DuckDB exactly as received")
           for t in RAW_TABLES])
def raw_tables(settings: PipelineSettings):
    """Load our records and every bank file into DuckDB. Each bank file passes 10 quality
    checks first; a failing file is quarantined, not loaded. Safe to run twice."""
    counts = load_raw(settings.data, settings.db)
    con = duckdb.connect(str(settings.db))
    quarantined = con.execute("SELECT COUNT(*) FROM quarantine_log").fetchone()[0]
    con.close()
    for t in RAW_TABLES:
        extra = {"quarantined_files": quarantined} if t == "raw_bank_settlement" else {}
        yield dg.MaterializeResult(asset_key=["raw", t], metadata={"rows": counts[t], **extra})


# ------------------------------------------------------------------ 3. dbt
dbt_project = DbtProject(project_dir=DBT_DIR, profiles_dir=DBT_DIR)
dbt_project.prepare_if_dev()                       # `dagster dev` re-reads the dbt project on start
if not dbt_project.manifest_path.exists():         # anywhere else (tests, CI): parse it once
    dbt_project.preparer.prepare(dbt_project)


class LayerGroups(DagsterDbtTranslator):
    """Group dbt assets by layer (staging, intermediate, marts), so the lineage reads left to right.
    dbt's sources become the raw_* assets above, which is what links the two halves."""

    def get_group_name(self, dbt_resource_props) -> str:
        if dbt_resource_props["resource_type"] == "seed":
            return "reference_data"
        fqn = dbt_resource_props["fqn"]          # e.g. ["payments", "staging", "stg_payments"]
        return fqn[1] if len(fqn) > 2 else "dbt"


@dbt_assets(manifest=dbt_project.manifest_path, project=dbt_project, dagster_dbt_translator=LayerGroups())
def dbt_models(context: dg.AssetExecutionContext, dbt: DbtCliResource, settings: PipelineSettings):
    """Every dbt seed, model and test: `dbt build`, model by model."""
    with payments_db(settings.db):
        yield from dbt.cli(["build"], context=context).stream()


# ------------------------------------------------------------------ 4. machine learning
@dg.asset(deps=[dg.AssetKey("int_payment_features"), dg.AssetKey("stg_chargebacks")],
          group_name="ml", kinds={"scikitlearn"})
def ml_fraud_scores(settings: PipelineSettings) -> dg.MaterializeResult:
    """A gradient-boosted model trained on fraud chargebacks (the labels a real company has),
    scoring every payment from 0 (looks normal) to 1 (looks like fraud)."""
    con = duckdb.connect(str(settings.db))
    try:
        trained_on, first_test_day = run_fraud_model(con)
    finally:
        con.close()
    return dg.MaterializeResult(metadata={
        "trained_on_payments": len(trained_on),
        "fraud_disputes_learned_from": int(trained_on["disputed_as_fraud"].sum()),
        "test_period_starts": str(first_test_day.date()),
    })


# ------------------------------------------------------------------ 5. serve
@dg.asset(deps=[dg.AssetKey(m) for m in ["daily_kpis", "dim_merchant", "recon_results", "recon_breaks",
                                          "fraud_alerts", "fct_transactions", "int_payment_features"]]
          + [ml_fraud_scores], group_name="serve", kinds={"parquet", "streamlit"})
def dashboard_snapshot(settings: PipelineSettings) -> dg.MaterializeResult:
    """The small Parquet snapshot the Streamlit dashboard reads (dashboard/data/)."""
    sizes = export(data_dir=settings.data, db_path=settings.db, out_dir=settings.dashboard)
    score = json.loads((settings.dashboard / "summary.json").read_text())["scorecard"]
    return dg.MaterializeResult(metadata={
        "size_kb": round(sum(size for _, size in sizes.values()) / 1024),
        "recon_recall": score["recon"]["recall"],
        "recon_precision": score["recon"]["precision"],
        "fraud_recall_rules_plus_model": round(score["fraud"]["both"]["recall"], 4),
        "fraud_precision_rules_plus_model": round(score["fraud"]["both"]["precision"], 4),
    })


# ------------------------------------------------------------------ checks (graded against the answer key)
@dg.asset_check(asset=dg.AssetKey("recon_breaks"), blocking=True,
                description="Reconciliation found every planted break, with the right type, and no false alarms.")
def recon_matches_answer_key(settings: PipelineSettings) -> dg.AssetCheckResult:
    key = pd.read_csv(settings.data / "answer_key" / "recon_breaks.csv", dtype={"rrn": str})
    con = duckdb.connect(str(settings.db))
    breaks = con.execute("SELECT * FROM recon_breaks").df()
    con.close()
    g = grade_recon(key, breaks)
    return dg.AssetCheckResult(passed=bool(g["recall"] == 1 and g["precision"] == 1), metadata={
        "planted": g["planted"], "found_with_right_type": g["right_type"], "false_alarms": g["false_alarms"]})


@dg.asset_check(asset=ml_fraud_scores, blocking=True,
                description="On the test month, the model ranks fraud far above chance (PR-AUC > 20x the fraud rate).")
def model_beats_chance(settings: PipelineSettings) -> dg.AssetCheckResult:
    key = pd.read_csv(settings.data / "answer_key" / "fraud_labels.csv")
    con = duckdb.connect(str(settings.db))
    feats = load_features(con)
    scores = con.execute("SELECT txn_id, fraud_score FROM ml_fraud_scores").df()
    con.close()
    is_test, _ = split_by_time(feats)
    test = feats.loc[is_test, ["txn_id"]].merge(scores, on="txn_id")
    truth = test["txn_id"].isin(key.loc[key["label"] == "FRAUD", "txn_id"])
    pr_auc, chance = average_precision_score(truth, test["fraud_score"]), truth.mean()
    return dg.AssetCheckResult(passed=bool(pr_auc > 20 * chance), metadata={
        "pr_auc": round(float(pr_auc), 3), "chance": round(float(chance), 4)})


@dg.asset_check(asset=dashboard_snapshot, blocking=True, description="The snapshot is small enough to commit to git (under 5 MB).")
def snapshot_is_small(settings: PipelineSettings) -> dg.AssetCheckResult:
    size = sum(p.stat().st_size for p in settings.dashboard.iterdir())
    return dg.AssetCheckResult(passed=size < 5 * 1024 * 1024, metadata={"size_kb": round(size / 1024)})


# ------------------------------------------------------------------ jobs and schedule
ASSETS = [simulated_data, raw_tables, dbt_models, ml_fraud_scores, dashboard_snapshot]
CHECKS = [recon_matches_answer_key, model_beats_chance, snapshot_is_small]

full_pipeline = dg.define_asset_job(
    "full_pipeline", selection=dg.AssetSelection.all(),
    description="Everything, start to finish: simulate, load, transform, reconcile, score, publish.")

every_morning = dg.ScheduleDefinition(
    name="every_morning", job=full_pipeline, cron_schedule="30 6 * * *", execution_timezone="Asia/Kolkata",
    description="6:30 am India time, after the bank's overnight settlement file lands, like a real recon team's "
                "morning run. Off until you switch it on in the Dagster UI.")

defs = dg.Definitions(
    assets=ASSETS,
    asset_checks=CHECKS,
    jobs=[full_pipeline],
    schedules=[every_morning],
    resources={"dbt": DbtCliResource(project_dir=dbt_project), "settings": PipelineSettings()},
    # One step at a time: DuckDB is a single file that only one process may write to at once.
    executor=dg.in_process_executor,
)
