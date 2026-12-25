# Every step of the pipeline is one command. Start with:  make help
#
#   make all          the whole pipeline, from nothing to a dashboard snapshot (~3 minutes)
#   make dashboard    look at the results     (http://localhost:8501)
#   make orchestrate  the same pipeline in Dagster, with lineage and a schedule (http://localhost:3000)
#
# .PHONY: these names are commands, not files. Without it, `make dashboard` sees the
# dashboard/ folder, decides there is nothing to do, and prints "up to date".
.PHONY: help setup all data ingest ingest-day break-file transform fraud-model evaluate export \
        dashboard orchestrate pipeline dbt-docs test lint ci clean

help:  ## list every command
	@grep -E '^[a-z-]+:.*## ' $(MAKEFILE_LIST) | awk 'BEGIN {FS = ":.*## "}; {printf "  make %-12s %s\n", $$1, $$2}'

setup:  ## install Python 3.12 and the exact package versions in uv.lock
	uv sync

all: setup data ingest transform fraud-model evaluate export  ## run the whole pipeline from scratch
	@printf "\nDone. See the results with:  make dashboard\n"

# ---- the pipeline, one step at a time
data:  ## 1. simulate 90 days of payments, bank files and the answer key
	uv run payments-sim

ingest:  ## 2. load everything into DuckDB, quality-checking each bank file
	uv run python -m payments_sim.ingest

ingest-day:  ## 2b. load one day's bank file only, e.g. make ingest-day DAY=2026-12-02
	uv run python -m payments_sim.ingest --day $(DAY)

break-file:  ## demo: damage one bank file so ingestion quarantines it, e.g. DAY=2026-12-02
	uv run python -m payments_sim.break_file $(DAY)

transform:  ## 3. dbt build: models, reconciliation, fraud rules and 121 tests
	cd dbt && uv run dbt build

fraud-model:  ## 4. train the fraud model on chargebacks and score every payment
	uv run python -m payments_sim.fraud_model

evaluate:  ## 5. grade recon and fraud detection against the answer key
	uv run python -m payments_sim.evaluate

export:  ## 6. write the small snapshot the dashboard reads (dashboard/data/)
	uv run python -m payments_sim.export

# ---- look at it
dashboard:  ## open the Streamlit dashboard on http://localhost:8501 (Ctrl+C to stop)
	uv run streamlit run dashboard/app.py

orchestrate:  ## open Dagster on http://localhost:3000: lineage, runs, checks, schedule (Ctrl+C to stop)
	mkdir -p .dagster && cp -n config/dagster.yaml .dagster/dagster.yaml 2>/dev/null || true
	DAGSTER_HOME=$(CURDIR)/.dagster uv run dagster dev -m payments_sim.definitions

pipeline:  ## run every step and check through Dagster, without the web page (what CI runs)
	uv run dagster job execute -m payments_sim.definitions -j full_pipeline

dbt-docs:  ## open dbt's docs and lineage graph in the browser
	cd dbt && uv run dbt docs generate && uv run dbt docs serve

# ---- quality
test:  ## run all tests
	uv run pytest -q

lint:  ## check the code style and catch mistakes like unused imports
	uv run ruff check .

ci: lint test  ## what GitHub runs on every push

clean:  ## delete everything generated (it can all be rebuilt with make all)
	rm -rf data .pytest_cache dbt/target dbt/logs .dagster
