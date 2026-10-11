"""On-demand refresh: what fits the 1.5% rule set RIGHT NOW. Lean, ~45 seconds, no background process.

    python now.py            # refresh 5m/15m/30m/1h for all coins, print essentials, open dashboard
    python now.py --quick    # only each coin's home timeframes (~15 s)
    python now.py --no-open  # don't launch the browser
    python now.py --full     # heavy 5000-bar pass for all pairs (~4 min). Run weekly: it rebuilds
                             # the history baseline (home timeframes, hunt rates, ATR medians).

Lean passes fetch a short window (600 bars) per pair, which is enough for the live numbers
(ATR now, stop distance, single-bar sweep rate). History-based numbers are merged in from
reports/scan_full.csv, the output of the last --full pass.
"""
import argparse
import os
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd

from volscan import alerts, dashboard, series as hist
from volscan.classify import band, fitness
from volscan.config import TIMEFRAMES, UNIVERSE
from volscan.hl_client import fetch_candles, meta_and_ctx
from volscan.metrics import summarize_live

ROOT = Path(__file__).resolve().parent
REPORTS = ROOT / "reports"
FULL = REPORTS / "scan_full.csv"

LIVE_TFS = ["5m", "15m", "30m", "1h"]   # 4h never fits 1.5%; shown stale from the full scan only
LIVE_BARS = 600
SPACING_S = 0.3                          # small requests are cheap on the rate limit
HOME_MIN_SWEET_PCT = 40.0
HISTORY_COLS = ["atr_pct_med", "sweet_hist_pct", "toohot_hist_pct", "trend_win_pct",
                "hunt_rate_pct", "trend_med_bars", "trend_n"]


def load_baseline() -> pd.DataFrame:
    if not FULL.exists():
        sys.exit("No reports/scan_full.csv yet. Run `python now.py --full` once first (about 4 minutes).")
    b = pd.read_csv(FULL)
    age_days = (datetime.now(timezone.utc) - datetime.fromtimestamp(FULL.stat().st_mtime, timezone.utc)).days
    if age_days >= 10:
        print(f"note: history baseline is {age_days} days old; run `python now.py --full` soon.")
    return b


def fetch_live(pairs, atr_medians: dict) -> tuple[list[dict], dict]:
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
        if i % 25 == 0:
            print(f"  {i}/{len(pairs)}", flush=True)
        time.sleep(SPACING_S)
    return rows, series


def build_table(base: pd.DataFrame, live_rows: list[dict]) -> pd.DataFrame:
    live = pd.DataFrame(live_rows)
    live_cols = ["atr_pct_now", "stop_in_atr", "bar_range_ge_stop_pct", "bar_range_p95_pct", "ft_med_bars", "as_of", "bars"]
    h = base[["coin", "tf"] + [c for c in HISTORY_COLS if c in base.columns]]
    t = h.merge(live[["coin", "tf"] + live_cols], on=["coin", "tf"], how="left", suffixes=("", "_live"))
    t["stale"] = t["atr_pct_now"].isna()
    # pairs not refreshed keep their last full-scan numbers, dimmed on the dashboard
    old = base.set_index(["coin", "tf"])
    for c in live_cols:
        if c in old.columns:
            t[c] = t[c].where(~t["stale"], t.set_index(["coin", "tf"]).index.map(old[c]))
    t["atr_ratio_now_vs_med"] = t["atr_pct_now"] / t["atr_pct_med"]
    t["band"] = t["stop_in_atr"].map(band)
    t["fitness"] = [fitness(r) for r in t.to_dict("records")]
    best = t.loc[t.groupby("coin")["sweet_hist_pct"].idxmax(), ["coin", "tf"]]
    t["home_tf"] = t["coin"].map(dict(zip(best["coin"], best["tf"])))
    t["is_home"] = t["sweet_hist_pct"] >= HOME_MIN_SWEET_PCT
    t["tradeable"] = (t["band"] == "SWEET") & t["is_home"] & ~t["stale"]
    try:
        ctx = meta_and_ctx()
        t = t.join(ctx[["funding_hr_pct", "day_ntl_vlm"]], on="coin")
    except Exception as e:
        print(f"  context fetch failed: {e}", file=sys.stderr)
    return t.sort_values(["coin", "tf"]).reset_index(drop=True)


def print_essentials(t: pd.DataFrame) -> None:
    fresh = t[~t["stale"]]
    now = datetime.now(timezone.utc).strftime("%H:%M UTC %d %b")
    one_h = fresh[fresh["tf"] == "1h"]
    compressed = int((one_h["atr_ratio_now_vs_med"] < 1).sum())
    print(f"\n===== ESSENTIALS  {now}  |  1h volatility below its median on {compressed}/{len(one_h)} coins =====")

    trade = fresh[fresh["tradeable"]].sort_values("fitness", ascending=False)
    print("\nTRADE NOW  (1.5% stop sits in the SWEET band on a home timeframe)")
    print(f"  {'pair':14s}{'stop/ATR':>9s}{'ATR%':>7s}{'sweep%':>8s}{'hunt%':>7s}{'bars to 1.5%':>14s}{'fit':>5s}")
    for r in trade.itertuples(index=False):
        print(f"  {r.coin + ' ' + r.tf:14s}{r.stop_in_atr:9.1f}{r.atr_pct_now:7.2f}{r.bar_range_ge_stop_pct:8.0f}"
              f"{r.hunt_rate_pct:7.0f}{r.ft_med_bars:14.0f}{r.fitness:5.0f}")
    if trade.empty:
        print("  none")

    watch = fresh[(fresh["band"] == "SWEET") & ~fresh["is_home"]].sort_values("fitness", ascending=False)
    print("\nWATCH  (SWEET today but not a home timeframe: it fits only because volatility is compressed)")
    print("  " + (", ".join(f"{r.coin} {r.tf} ({r.stop_in_atr:.1f})" for r in watch.itertuples(index=False)) or "none"))

    hot = fresh.groupby("coin")["band"].apply(lambda s: set(s) <= {"TOO_HOT", "TIGHT"})
    avoid = sorted(hot[hot].index)
    print("\nAVOID  (stop inside the noise on every timeframe up to 1h)")
    print("  " + (", ".join(avoid) or "none"))

    exp = one_h[one_h["atr_ratio_now_vs_med"] >= 1.0].sort_values("atr_ratio_now_vs_med", ascending=False)
    print("\nEXPANDING  (1h ATR at or above its median: trade one timeframe lower than usual)")
    print("  " + (", ".join(f"{r.coin} {r.atr_ratio_now_vs_med:.2f}x" for r in exp.itertuples(index=False)) or "none"))
    print()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--full", action="store_true", help="heavy 5000-bar pass, rebuilds the history baseline")
    ap.add_argument("--quick", action="store_true", help="refresh only home timeframes")
    ap.add_argument("--no-open", action="store_true")
    ap.add_argument("--coins", nargs="+", default=UNIVERSE)
    args = ap.parse_args()

    if args.full:
        from live import Scanner
        sc = Scanner(args.coins, TIMEFRAMES)
        t = sc.cycle(force_all=True)
        t["stale"] = False
        print_essentials(t)
        all_series = hist.load()
    else:
        base = load_baseline()
        pairs = [(c, tf) for c in args.coins for tf in LIVE_TFS]
        if args.quick:
            home = base[base["sweet_hist_pct"] >= HOME_MIN_SWEET_PCT]
            pairs = [(r.coin, r.tf) for r in home.itertuples() if r.coin in args.coins and r.tf in LIVE_TFS]
        print(f"refreshing {len(pairs)} pairs ({LIVE_BARS} bars each)...", flush=True)
        medians = {(r.coin, r.tf): r.atr_pct_med for r in base.itertuples()}
        rows, new_series = fetch_live(pairs, medians)
        t = build_table(base, rows)
        t.to_csv(REPORTS / "scan_latest.csv", index=False)
        print_essentials(t)
        all_series = hist.merge(new_series)

    path = dashboard.write(t, alerts.recent(), all_series)
    print(f"dashboard: {path}")
    if not args.no_open:
        try:
            os.startfile(path)  # Windows
        except (AttributeError, OSError):
            pass


if __name__ == "__main__":
    main()
