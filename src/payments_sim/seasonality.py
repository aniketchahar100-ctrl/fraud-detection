"""How busy each day is: weekdays, salary days, festivals and the festive sale season."""

from datetime import date


def in_festive_season(day: date, cfg: dict) -> bool:
    season = cfg["festive_season"]
    return season["start"] <= day <= season["end"]


def day_volume_factor(day: date, cfg: dict) -> float:
    """Multiply an ordinary day's payment count by this. 1.0 = an ordinary day."""
    factor = cfg["weekday_factor"][day.weekday()]
    if day.day in cfg["salary_days"]:
        factor *= cfg["salary_day_factor"]
    if in_festive_season(day, cfg):
        factor *= cfg["festive_season"]["volume_factor"]
    factor *= cfg["festival_days"].get(day, 1.0)          # 1.0 if it's not a festival
    return factor


def category_weight(category: str, day: date, cfg: dict) -> float:
    """How much more likely a shop of this category is to be paid on this day."""
    if in_festive_season(day, cfg):
        return cfg["festive_season"]["category_boost"].get(category, 1.0)
    return 1.0
