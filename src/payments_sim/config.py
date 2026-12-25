"""Read config/settings.yaml into a Python dictionary."""

from pathlib import Path

import yaml

# The project folder, worked out from this file's own location, so settings are found
# whichever folder a command (or a Dagster worker) is started from.
PROJECT_ROOT = Path(__file__).resolve().parents[2]
SETTINGS = PROJECT_ROOT / "config" / "settings.yaml"


class PipelineError(RuntimeError):
    """A problem the person running the pipeline can fix; the message says how.
    Library code raises this; only the command-line entry points turn it into an exit."""


def load_config(path: str | Path = SETTINGS) -> dict:
    with open(path) as f:
        return yaml.safe_load(f)


def weighted_pick(rng, options: dict) -> str:
    """Pick one key from {option: weight}, e.g. {"UPI": 0.8, "CARD": 0.2}."""
    return rng.choices(list(options), weights=list(options.values()))[0]
