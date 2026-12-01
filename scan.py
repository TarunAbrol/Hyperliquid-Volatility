"""Scan the token universe across timeframes and report how volatile each token/timeframe pair
is: current ATR as % of price and how it compares with the pair's own history.

Usage:
    python scan.py                 # fetch fresh data, write reports/scan_<ts>.csv, print summary
    python scan.py --cached        # reuse data/ CSVs (no network)
    python scan.py --tfs 15m 1h    # restrict timeframes
    python scan.py --coins BTC ETH # restrict coins
"""
import argparse
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd

from volscan.classify import regime
from volscan.config import TIMEFRAMES, UNIVERSE
from volscan.hl_client import REQUEST_SPACING_S, load_candles, meta_and_ctx
from volscan.metrics import summarize

REPORTS = Path(__file__).resolve().parent / "reports"


def run(coins, tfs, refresh=True) -> pd.DataFrame:
    rows = []
    total = len(coins) * len(tfs)
    done = 0
    for coin in coins:
        for tf in tfs:
            try:
                df = load_candles(coin, tf, refresh=refresh)
                if len(df) < 300:
                    print(f"  {coin:9s} {tf:>3s}: only {len(df)} bars, skipped", file=sys.stderr)
                    continue
                r = {"coin": coin, "tf": tf}
                r.update(summarize(df, tf))
                r["regime"] = regime(r["atr_ratio_now_vs_med"])
                rows.append(r)
            except Exception as e:  # keep scanning on single failures
                print(f"  {coin:9s} {tf:>3s}: ERROR {e}", file=sys.stderr)
            done += 1
            if refresh:
                time.sleep(REQUEST_SPACING_S)
            if done % 10 == 0:
                print(f"  ...{done}/{total}", file=sys.stderr)
    out = pd.DataFrame(rows)
    try:
        ctx = meta_and_ctx()
        out = out.join(ctx[["funding_hr_pct", "day_ntl_vlm"]], on="coin")
    except Exception as e:
        print(f"  context fetch failed: {e}", file=sys.stderr)
    return out


def print_summary(out: pd.DataFrame, tfs):
    pd.set_option("display.width", 200)
    pd.set_option("display.max_rows", 500)
    print("\n=== Current ATR(14) as % of price ===")
    piv = out.pivot(index="coin", columns="tf", values="atr_pct_now").reindex(columns=tfs)
    print(piv.round(3).to_string())

    print("\n=== Multi-month median ATR % (normal) ===")
    piv = out.pivot(index="coin", columns="tf", values="atr_pct_med").reindex(columns=tfs)
    print(piv.round(3).to_string())

    print("\n=== Current ATR vs its median (1.00 = normal) ===")
    piv = out.pivot(index="coin", columns="tf", values="atr_ratio_now_vs_med").reindex(columns=tfs)
    print(piv.round(2).to_string())

    cols = ["coin", "tf", "regime", "atr_pct_now", "atr_pct_med", "atr_ratio_now_vs_med",
            "bar_range_med_pct", "bar_range_p95_pct"]
    print("\n=== Most expanded pairs vs their own normal ===")
    print(out.sort_values("atr_ratio_now_vs_med", ascending=False)[cols].head(15).round(3).to_string(index=False))
    print("\n=== Most compressed pairs vs their own normal ===")
    print(out.sort_values("atr_ratio_now_vs_med")[cols].head(15).round(3).to_string(index=False))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--cached", action="store_true", help="use data/ cache, no network")
    ap.add_argument("--tfs", nargs="+", default=TIMEFRAMES)
    ap.add_argument("--coins", nargs="+", default=UNIVERSE)
    args = ap.parse_args()

    out = run(args.coins, args.tfs, refresh=not args.cached)
    REPORTS.mkdir(exist_ok=True)
    ts = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M")
    path = REPORTS / f"scan_{ts}.csv"
    out.to_csv(path, index=False)
    out.to_csv(REPORTS / "scan_latest.csv", index=False)
    print_summary(out, args.tfs)
    print(f"\nSaved {path}")


if __name__ == "__main__":
    main()
