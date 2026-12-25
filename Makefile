.PHONY: setup data test clean

setup:
	uv sync

data:
	uv run payments-sim

test:
	uv run pytest -q

clean:
	rm -rf data .pytest_cache

ingest:
	uv run python -m payments_sim.ingest

ingest-day:
	uv run python -m payments_sim.ingest --day $(DAY)

break-file:
	uv run python -m payments_sim.break_file $(DAY)

transform:
	cd dbt && uv run dbt build

dbt-docs:
	cd dbt && uv run dbt docs generate && uv run dbt docs serve

evaluate:
	uv run python -m payments_sim.evaluate

fraud-model:
	uv run python -m payments_sim.fraud_model

export:
	uv run python -m payments_sim.export

dashboard:
	uv run streamlit run dashboard/app.py

.PHONY: export dashboard
