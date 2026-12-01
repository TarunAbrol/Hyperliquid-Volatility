"""Volatility regime of a coin/timeframe: current ATR compared with its own multi-month median."""
import numpy as np

# (lower bound, upper bound, name, colour) on the ratio ATR now / median ATR
REGIMES = [
    (0.0, 0.7, "COMPRESSED", "#1d3f8f"),
    (0.7, 0.9, "QUIET", "#2f4a6b"),
    (0.9, 1.1, "NORMAL", "#374151"),
    (1.1, 1.4, "ACTIVE", "#8a4a1c"),
    (1.4, np.inf, "EXPANDED", "#8b1d1d"),
]
REGIME_COLOR = {name: col for _, _, name, col in REGIMES} | {"NA": "#111827"}


def regime(ratio: float) -> str:
    if ratio is None or np.isnan(ratio):
        return "NA"
    for lo, hi, name, _ in REGIMES:
        if lo <= ratio < hi:
            return name
    return "NA"
