"""Read config/settings.yaml into a Python dictionary."""

from pathlib import Path

import yaml


def load_config(path: str | Path = "config/settings.yaml") -> dict:
    with open(path) as f:
        return yaml.safe_load(f)


def weighted_pick(rng, options: dict) -> str:
    """Pick one key from {option: weight}, e.g. {"UPI": 0.8, "CARD": 0.2}."""
    return rng.choices(list(options), weights=list(options.values()))[0]
