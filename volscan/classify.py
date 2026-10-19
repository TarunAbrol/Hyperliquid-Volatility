"""Turn metric rows into a plain-English volatility class for the fixed-% stop rule set."""
import numpy as np

from .config import BREAKEVEN_WR

# Stop distance measured in current ATRs of the entry timeframe.
# Below 1.5 a single ordinary bar can take the stop; above 6 the target needs so many bars
# that you are really trading a higher timeframe and should move up.
BANDS = [
    (0.0, 1.5, "TOO_HOT"),
    (1.5, 2.5, "TIGHT"),
    (2.5, 6.0, "SWEET"),
    (6.0, 12.0, "SLOW"),
    (12.0, np.inf, "DEAD"),
]


def band(stop_in_atr: float) -> str:
    if stop_in_atr is None or np.isnan(stop_in_atr):
        return "NA"
    for lo, hi, name in BANDS:
        if lo <= stop_in_atr < hi:
            return name
    return "NA"


def fitness(row: dict) -> float:
    """0-100 score. Rewards: stop in SWEET band, low single-bar sweep rate,
    high trend-conditional win rate, low hunt rate, median resolution within 5-40 bars."""
    s = 0.0
    k = row["stop_in_atr"]
    if np.isnan(k):
        return np.nan
    # 40 pts: closeness to the centre of the sweet band (~3.5 ATR), log-scaled
    s += 40 * max(0.0, 1 - abs(np.log(k / 3.5)) / np.log(3.0))
    # 15 pts: single-bar sweep risk
    s += 15 * max(0.0, 1 - row["bar_range_ge_stop_pct"] / 10)
    # 25 pts: trend-conditional win rate relative to the rule set's break-even
    # (0 pts at 8 points below break-even, full marks 12 points above it)
    w = row.get("trend_win_pct", np.nan)
    if not np.isnan(w):
        s += 25 * min(1.0, max(0.0, (w - (BREAKEVEN_WR - 8)) / 20))
    # 10 pts: low hunt rate
    h = row.get("hunt_rate_pct", np.nan)
    if not np.isnan(h):
        s += 10 * max(0.0, 1 - h / 60)
    # 10 pts: resolution speed between 5 and 40 bars
    m = row.get("ft_med_bars", np.nan)
    if not np.isnan(m):
        s += 10 * (1.0 if 5 <= m <= 40 else max(0.0, 1 - abs(np.log(m / 15)) / np.log(6)))
    return round(s, 1)
