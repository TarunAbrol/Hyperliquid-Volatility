"""Compact per-pair history series for the dashboard charts.

Each pair stores up to MAX_POINTS of (time, stop_in_atr, atr_ratio) so a cell can show a
sparkline and expand into a full chart. Persisted to dashboard/series.json so pairs that a lean
pass does not refresh keep their last history.
"""
import json
from pathlib import Path

import numpy as np
import pandas as pd

from .config import STOP_PCT
from .metrics import atr_pct

MAX_POINTS = 150
PATH = Path(__file__).resolve().parent.parent / "dashboard" / "series.json"


def key(coin: str, tf: str) -> str:
    return f"{coin}|{tf}"


def build(df: pd.DataFrame, atr_median: float | None = None) -> dict:
    """Downsampled history of stop distance (ATRs) and ATR ratio for one coin/timeframe."""
    a = atr_pct(df).dropna()
    med = float(atr_median) if atr_median else float(a.median())
    k = (STOP_PCT / a).replace([np.inf, -np.inf], np.nan).dropna()
    step = max(1, int(np.ceil(len(k) / MAX_POINTS)))
    idx = list(range(len(k) - 1, -1, -step))[::-1]   # always include the latest bar
    kk = k.iloc[idx]
    return {
        "t": [int(ts.timestamp() * 1000) for ts in kk.index],
        "k": [round(float(v), 2) for v in kk.values],
        "r": [round(float(a.loc[ts] / med), 2) if med else None for ts in kk.index],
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
