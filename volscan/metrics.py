"""Volatility / stop-fitness metrics for a fixed %-stop / fixed %-target rule set
(STOP_PCT and TARGET_PCT in config; the bracket may be asymmetric).

All functions take an OHLC DataFrame (open, high, low, close) and return plain numbers
so they can be dropped into a table row.
"""
import numpy as np
import pandas as pd

from .config import STOP_PCT, TARGET_PCT

# Forward horizon (in bars) used by the first-touch simulation, per timeframe.
HORIZON_BARS = {"5m": 576, "15m": 384, "30m": 288, "1h": 240, "4h": 120}


def atr_pct(df: pd.DataFrame, n: int = 14) -> pd.Series:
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


def ema(s: pd.Series, n: int) -> pd.Series:
    return s.ewm(span=n, adjust=False).mean()


def first_touch(df: pd.DataFrame, horizon: int, stop_pct=STOP_PCT, target_pct=TARGET_PCT):
    """For a LONG entered at each bar's close, find which of +target / -stop is touched first.

    Returns (outcome, bars_to_resolve, later_target_hit, valid):
      outcome: +1 target first, -1 stop first, 0 unresolved within horizon.
               Bars where both levels are touched in the same bar count as -1 (conservative).
      bars_to_resolve: bars until resolution (nan if unresolved).
      later_target_hit: for stopped trades, True if +target from entry was still reached
               within the horizon after the stop (the "stop hunt, then the move happens" case).
      valid: entry had a full horizon of future bars available.
    Short-side results are obtained by calling with a price-inverted frame (see trend_conditional).
    """
    close = df["close"].to_numpy()
    high = df["high"].to_numpy()
    low = df["low"].to_numpy()
    n = len(close)
    up = close * (1 + target_pct / 100)
    dn = close * (1 - stop_pct / 100)

    outcome = np.zeros(n, dtype=np.int8)
    t_res = np.full(n, np.nan)
    up_time = np.full(n, np.nan)   # first bar offset where target touched (regardless of stop)
    dn_time = np.full(n, np.nan)

    for j in range(1, horizon + 1):
        if j >= n:
            break
        m = n - j
        hit_up = (high[j:] >= up[:m]) & np.isnan(up_time[:m])
        hit_dn = (low[j:] <= dn[:m]) & np.isnan(dn_time[:m])
        up_time[:m][hit_up] = j
        dn_time[:m][hit_dn] = j

    resolved = ~np.isnan(up_time) | ~np.isnan(dn_time)
    ut = np.where(np.isnan(up_time), np.inf, up_time)
    dt = np.where(np.isnan(dn_time), np.inf, dn_time)
    outcome[resolved & (ut < dt)] = 1
    outcome[resolved & (dt <= ut)] = -1          # ties -> stop (conservative)
    t_res[resolved] = np.minimum(ut, dt)[resolved]
    later_target = (outcome == -1) & ~np.isnan(up_time)
    valid = np.arange(n) < n - horizon
    return outcome, t_res, later_target, valid


def _invert(df: pd.DataFrame) -> pd.DataFrame:
    """Mirror prices so a short becomes a long: p -> 1/p (swaps high/low)."""
    inv = pd.DataFrame(index=df.index)
    inv["open"] = 1 / df["open"]
    inv["close"] = 1 / df["close"]
    inv["high"] = 1 / df["low"]
    inv["low"] = 1 / df["high"]
    return inv


def trend_conditional(df: pd.DataFrame, horizon: int, fast: int = 20, slow: int = 50) -> dict:
    """Win rate of trading WITH a simple trend filter (close>EMA20>EMA50 long, mirror for short)
    using the fixed stop/target. This is the "I read the trend right on this timeframe,
    did the stop survive?" number. Also returns hunt_rate: share of stopped trend trades
    where price still reached the original target afterwards."""
    e_fast = ema(df["close"], fast)
    e_slow = ema(df["close"], slow)
    long_ok = ((df["close"] > e_fast) & (e_fast > e_slow)).to_numpy()
    short_ok = ((df["close"] < e_fast) & (e_fast < e_slow)).to_numpy()

    o_l, t_l, hunt_l, v_l = first_touch(df, horizon)
    o_s, t_s, hunt_s, v_s = first_touch(_invert(df), horizon)

    sel = np.concatenate([long_ok & v_l & (o_l != 0), short_ok & v_s & (o_s != 0)])
    o = np.concatenate([o_l, o_s])[sel]
    t = np.concatenate([t_l, t_s])[sel]
    hunt = np.concatenate([hunt_l, hunt_s])[sel]

    n_tr = int(sel.sum())
    if n_tr == 0:
        return {"trend_n": 0, "trend_win_pct": np.nan, "hunt_rate_pct": np.nan, "trend_med_bars": np.nan}
    stopped = o == -1
    return {
        "trend_n": n_tr,
        "trend_win_pct": float((o == 1).mean() * 100),
        "hunt_rate_pct": float(hunt[stopped].mean() * 100) if stopped.any() else 0.0,
        "trend_med_bars": float(np.nanmedian(t)),
    }


def summarize_live(df: pd.DataFrame, tf: str) -> dict:
    """Cheap, current-state metrics from a short candle window (a few hundred bars).

    History-dependent columns (ATR median, trend win, hunt rate, sweet_hist) are NOT computed here;
    now.py merges them in from the last full scan."""
    horizon = min(HORIZON_BARS[tf], max(50, len(df) // 3))
    a = atr_pct(df)
    rng = bar_range_pct(df)
    o, t, _, valid = first_touch(df, horizon)
    ok = valid & (o != 0)
    cur_atr = float(a.iloc[-1])
    return {
        "bars": len(df),
        "atr_pct_now": cur_atr,
        "stop_in_atr": STOP_PCT / cur_atr if cur_atr else np.nan,
        "bar_range_ge_stop_pct": float((rng >= STOP_PCT).mean() * 100),
        "bar_range_p95_pct": float(rng.quantile(0.95)),
        "ft_med_bars": float(np.nanmedian(t[ok])) if ok.any() else np.nan,
        "as_of": df.index[-1].isoformat(),
    }


def summarize(df: pd.DataFrame, tf: str) -> dict:
    """Full metric row for one coin/timeframe."""
    horizon = HORIZON_BARS[tf]
    a = atr_pct(df)
    rng = bar_range_pct(df)
    o, t, _, valid = first_touch(df, horizon)
    ok = valid & (o != 0)

    cur_atr = float(a.iloc[-1])
    med_atr = float(a.median())
    k_hist = (STOP_PCT / a.dropna())
    row = {
        "bars": len(df),
        "sweet_hist_pct": float(((k_hist >= 2.5) & (k_hist < 6.0)).mean() * 100),
        "toohot_hist_pct": float((k_hist < 1.5).mean() * 100),
        "atr_pct_now": cur_atr,
        "atr_pct_med": med_atr,
        "atr_ratio_now_vs_med": cur_atr / med_atr if med_atr else np.nan,
        "stop_in_atr": STOP_PCT / cur_atr if cur_atr else np.nan,
        "bar_range_ge_stop_pct": float((rng >= STOP_PCT).mean() * 100),
        "bar_range_p95_pct": float(rng.quantile(0.95)),
        "ft_med_bars": float(np.nanmedian(t[ok])) if ok.any() else np.nan,
        "ft_unresolved_pct": float((o[valid] == 0).mean() * 100) if valid.any() else np.nan,
    }
    row.update(trend_conditional(df, horizon))
    return row
