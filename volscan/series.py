"""Compact per-pair history series for the dashboard charts.

Each pair stores up to MAX_POINTS of (time, ATR % of price, ATR vs its median) so a cell can show a
sparkline and expand into a full chart. Persisted to dashboard/series.json so pairs that a lean
pass does not refresh keep their last history.
"""
import json
from pathlib import Path

import numpy as np
import pandas as pd

from .metrics import atr_pct

MAX_POINTS = 150
PATH = Path(__file__).resolve().parent.parent / "dashboard" / "series.json"


def key(coin: str, tf: str) -> str:
    return f"{coin}|{tf}"


def build(df: pd.DataFrame, atr_median: float | None = None) -> dict:
    """Downsampled history of ATR % of price and ATR vs median for one coin/timeframe."""
    a = atr_pct(df).replace([np.inf, -np.inf], np.nan).dropna()
    med = float(atr_median) if atr_median and not np.isnan(atr_median) else float(a.median())
    step = max(1, int(np.ceil(len(a) / MAX_POINTS)))
    idx = list(range(len(a) - 1, -1, -step))[::-1]   # always include the latest bar
    aa = a.iloc[idx]
    return {
        "t": [int(ts.timestamp() * 1000) for ts in aa.index],
        "a": [round(float(v), 4) for v in aa.values],
        "r": [round(float(v / med), 2) if med else None for v in aa.values],
        "med": round(med, 4),
    }


def load() -> dict:
    if PATH.exists():
        try:
            return json.loads(PATH.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            return {}
    return {}


def save(series: dict) -> None:
    PATH.parent.mkdir(exist_ok=True)
    PATH.write_text(json.dumps(series, separators=(",", ":")), encoding="utf-8")


def merge(new: dict) -> dict:
    """Overlay freshly computed series on the persisted ones and persist the result."""
    allseries = load()
    allseries.update(new)
    save(allseries)
    return allseries
