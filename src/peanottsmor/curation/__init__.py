"""Silver → Gold: named, versioned curation rules over typed observations."""

from .monthly import (
    CALENDAR_MONTH_MEAN,
    GOLD_ROOT,
    GoldSnapshot,
    curate_calendar_month_mean,
)

__all__ = ["CALENDAR_MONTH_MEAN", "GOLD_ROOT", "GoldSnapshot", "curate_calendar_month_mean"]
