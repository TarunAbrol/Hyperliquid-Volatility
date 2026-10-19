"""On-demand refresh: what fits the fixed-% rule set RIGHT NOW. Lean, ~70 seconds, no background process.

    python now.py            # refresh 5m/15m/30m/1h for all coins, print essentials, open dashboard
    python now.py --quick    # only each coin's home timeframes (~15 s)
    python now.py --no-open  # don't launch the browser
    python now.py --full     # heavy 5000-bar pass for all pairs (~4 min). Run weekly: it rebuilds
                             # the history baseline (home timeframes, hunt rates, ATR medians).

Lean passes fetch a short window (600 bars) per pair, which is enough for the live numbers
(ATR now, stop distance, single-bar sweep rate). History-based numbers are merged in from
reports/scan_full.csv, the output of the last --full pass. The hosted app (api/index.py) runs the
same pipeline; see volscan/pipeline.py.
"""
import argparse
import os
import sys
from datetime import datetime, timezone

import pandas as pd

from volscan import alerts, dashboard, mtf, pipeline, series as hist
from volscan.config import BREAKEVEN_WR, STOP_PCT, TARGET_PCT, TIMEFRAMES, UNIVERSE

REPORTS = pipeline.ROOT / "reports"


def print_essentials(t: pd.DataFrame) -> None:
    fresh = t[~t["stale"]]
    now = datetime.now(timezone.utc).strftime("%H:%M UTC %d %b")
    one_h = fresh[fresh["tf"] == "1h"]
    compressed = int((one_h["atr_ratio_now_vs_med"] < 1).sum())
    print(f"\n===== ESSENTIALS  {now}  |  1h volatility below its median on {compressed}/{len(one_h)} coins =====")

    trade = fresh[fresh["tradeable"]].sort_values("fitness", ascending=False)
    print(f"\nTRADE NOW  ({STOP_PCT}% stop sits in the SWEET band on a home timeframe; "
          f"target {TARGET_PCT}%, break-even win rate {BREAKEVEN_WR:.0f}%)")
    print(f"  {'pair':14s}{'stop/ATR':>9s}{'ATR%':>7s}{'sweep%':>8s}{'hunt%':>7s}{'bars to resolve':>16s}{'fit':>5s}")
    for r in trade.itertuples(index=False):
        print(f"  {r.coin + ' ' + r.tf:14s}{r.stop_in_atr:9.1f}{r.atr_pct_now:7.2f}{r.bar_range_ge_stop_pct:8.0f}"
              f"{r.hunt_rate_pct:7.0f}{r.ft_med_bars:16.0f}{r.fitness:5.0f}")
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
        t = Scanner(args.coins, TIMEFRAMES).cycle(force_all=True)
        t["stale"] = False
        print_essentials(t)
        all_series = hist.load()
    else:
        try:
            base = pipeline.load_baseline()
        except FileNotFoundError as e:
            sys.exit(str(e))
        age = pipeline.baseline_age_days()
        if age >= 10:
            print(f"note: history baseline is {age:.0f} days old; run `python now.py --full` soon.")
        pairs = pipeline.home_pairs(base, args.coins) if args.quick else pipeline.live_pairs(args.coins)
        print(f"refreshing {len(pairs)} pairs ({pipeline.LIVE_BARS} bars each)...", flush=True)
        rows, new_series = pipeline.fetch_live(pairs, pipeline.medians(base), log=lambda m: print(m, flush=True))
        t = pipeline.assemble(base, rows)
        REPORTS.mkdir(exist_ok=True)
        t.to_csv(REPORTS / "scan_latest.csv", index=False)
        print_essentials(t)
        all_series = hist.merge(new_series)

    print(f"BTC multi-timeframe history...", flush=True)
    try:
        mtf.save_local(mtf.build())
    except Exception as e:
        print(f"  mtf build failed, keeping last copy: {e}")
    path = dashboard.write(t, alerts.recent(), all_series)
    print(f"dashboard: {path}")
    if not args.no_open:
        try:
            os.startfile(path)  # Windows
        except (AttributeError, OSError):
            pass


if __name__ == "__main__":
    main()
