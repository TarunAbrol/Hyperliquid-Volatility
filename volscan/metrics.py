"""Volatility metrics. No stop or target: everything here describes how much price moves.

All functions take an OHLC DataFrame (open, high, low, close) and return plain numbers
so they can be dropped into a table row.
"""
import numpy as np
import pandas as pd

from .config import ATR_N


def atr_pct(df: pd.DataFrame, n: int = ATR_N) -> pd.Series:
    """ATR(n) expressed as % of close."""
    prev_close = df["close"].shift(1)
    tr = pd.concat([
        df["high"] - df["low"],
        (df["high"] - prev_close).abs(),
        (df["low"] - prev_close).abs(),
    ], axis=1).max(axis=1)
    atr = tr.ewm(alpha=1 / n, adjust=False).mean()
    return atr / df["close"] * 100


def bar_range_pct(df: pd.DataFrame) -> pd.Series:
    return (df["high"] - df["low"]) / df["open"] * 100


def summarize_live(df: pd.DataFrame, tf: str) -> dict:
    """Current-state metrics from a short candle window (a few hundred bars).

    The multi-month ATR median is NOT computed here; the pipeline merges it in from the last
    full scan so "vs normal" always compares against the long history."""
    a = atr_pct(df)
    rng = bar_range_pct(df)
    return {
        "bars": len(df),
        "atr_pct_now": float(a.iloc[-1]),
        "bar_range_med_pct": float(rng.median()),
        "bar_range_p95_pct": float(rng.quantile(0.95)),
        "as_of": df.index[-1].isoformat(),
    }


def summarize(df: pd.DataFrame, tf: str) -> dict:
    """Full metric row for one coin/timeframe from a long history (the weekly baseline)."""
    a = atr_pct(df).dropna()
    cur_atr = float(a.iloc[-1])
    med_atr = float(a.median())
    row = summarize_live(df, tf)
    row.update({
        "atr_pct_med": med_atr,
        "atr_ratio_now_vs_med": cur_atr / med_atr if med_atr else np.nan,
    })
    return row
