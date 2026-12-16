.PHONY: setup data test clean

setup:
	uv sync

data:
	uv run payments-sim

test:
	uv run pytest -q

clean:
	rm -rf data .pytest_cache
