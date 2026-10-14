"""Core refresh pipeline shared by now.py (local, on demand) and api/index.py (hosted).

Lean refresh = fetch a short candle window (LIVE_BARS) per pair for the live numbers, then merge
the history-based numbers from the last full scan (reports/scan_full.csv).
"""
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd

from . import series as hist
from .classify import band, fitness
from .config import UNIVERSE
from .hl_client import fetch_candles, meta_and_ctx
from .metrics import summarize_live

ROOT = Path(__file__).resolve().parent.parent
FULL = ROOT / "reports" / "scan_full.csv"

LIVE_TFS = ["5m", "15m", "30m", "1h"]   # 4h never fits 1.5%; shown stale from the full scan only
LIVE_BARS = 600
SPACING_S = 0.3                          # small requests are cheap on the rate limit
HOME_MIN_SWEET_PCT = 40.0
HISTORY_COLS = ["atr_pct_med", "sweet_hist_pct", "toohot_hist_pct", "trend_win_pct",
                "hunt_rate_pct", "trend_med_bars", "trend_n"]
LIVE_COLS = ["atr_pct_now", "stop_in_atr", "bar_range_ge_stop_pct", "bar_range_p95_pct",
             "ft_med_bars", "as_of", "bars"]


def load_baseline() -> pd.DataFrame:
    if not FULL.exists():
        raise FileNotFoundError("reports/scan_full.csv missing: run `python now.py --full` once")
    return pd.read_csv(FULL)


def baseline_age_days() -> float:
    """Age of the baseline from the newest candle it contains (file mtimes are not reliable after git)."""
    if not FULL.exists():
        return float("inf")
    try:
        newest = pd.to_datetime(pd.read_csv(FULL, usecols=["as_of"])["as_of"], utc=True).max()
        return (datetime.now(timezone.utc) - newest.to_pydatetime()).days
    except Exception:
        return (datetime.now(timezone.utc) - datetime.fromtimestamp(FULL.stat().st_mtime, timezone.utc)).days


def medians(base: pd.DataFrame) -> dict:
    return {(r.coin, r.tf): r.atr_pct_med for r in base.itertuples()}


def live_pairs(coins=UNIVERSE, tfs=LIVE_TFS) -> list[tuple[str, str]]:
    return [(c, tf) for c in coins for tf in tfs]


def home_pairs(base: pd.DataFrame, coins=UNIVERSE, tfs=LIVE_TFS) -> list[tuple[str, str]]:
    home = base[base["sweet_hist_pct"] >= HOME_MIN_SWEET_PCT]
    return [(r.coin, r.tf) for r in home.itertuples() if r.coin in coins and r.tf in tfs]


def chunks(pairs: list, n: int) -> list[list]:
    size = -(-len(pairs) // n)
    return [pairs[i:i + size] for i in range(0, len(pairs), size)]


def fetch_live(pairs, atr_medians: dict, spacing: float = SPACING_S, log=None) -> tuple[list[dict], dict]:
    """Fetch LIVE_BARS candles per pair; return (metric rows, history series)."""
    rows, series = [], {}
    for i, (coin, tf) in enumerate(pairs, 1):
        try:
            df = fetch_candles(coin, tf, n=LIVE_BARS)
            if len(df) < 100:
                continue
            r = {"coin": coin, "tf": tf}
            r.update(summarize_live(df, tf))
            rows.append(r)
            series[hist.key(coin, tf)] = hist.build(df, atr_medians.get((coin, tf)))
        except Exception as e:
            print(f"  {coin} {tf}: {e}", file=sys.stderr)
        if log and i % 25 == 0:
            log(f"  {i}/{len(pairs)}")
        time.sleep(spacing)
    return rows, series


def assemble(base: pd.DataFrame, rows: list[dict], with_ctx: bool = True) -> pd.DataFrame:
    """Merge live rows into the baseline: band, fitness, home TF, tradeable, stale flags."""
    live = pd.DataFrame(rows, columns=["coin", "tf"] + LIVE_COLS)
    h = base[["coin", "tf"] + [c for c in HISTORY_COLS if c in base.columns]]
    t = h.merge(live, on=["coin", "tf"], how="left")
    t["stale"] = t["atr_pct_now"].isna()
    old = base.set_index(["coin", "tf"])
    keyed = t.set_index(["coin", "tf"]).index
    for c in LIVE_COLS:
        if c in old.columns:
            t[c] = t[c].where(~t["stale"], pd.Series(keyed.map(old[c]), index=t.index))
    t["atr_ratio_now_vs_med"] = t["atr_pct_now"] / t["atr_pct_med"]
    t["band"] = t["stop_in_atr"].map(band)
    t["fitness"] = [fitness(r) for r in t.to_dict("records")]
    best = t.loc[t.groupby("coin")["sweet_hist_pct"].idxmax(), ["coin", "tf"]]
    t["home_tf"] = t["coin"].map(dict(zip(best["coin"], best["tf"])))
    t["is_home"] = t["sweet_hist_pct"] >= HOME_MIN_SWEET_PCT
    t["tradeable"] = (t["band"] == "SWEET") & t["is_home"] & ~t["stale"]
    if with_ctx:
        try:
            ctx = meta_and_ctx()
            t = t.join(ctx[["funding_hr_pct", "day_ntl_vlm"]], on="coin")
        except Exception as e:
            print(f"  context fetch failed: {e}", file=sys.stderr)
    return t.sort_values(["coin", "tf"]).reset_index(drop=True)


def table_from_records(records: list[dict]) -> pd.DataFrame:
    """Rebuild a table from JSON records (as stored by the hosted app)."""
    t = pd.DataFrame(records)
    for c in ("stale", "is_home", "tradeable"):
        if c in t.columns:
            t[c] = t[c].fillna(False).astype(bool)
    return t
