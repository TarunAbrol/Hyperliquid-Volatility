"""Scan the token universe across timeframes and rank token/timeframe pairs by how well a
fixed %-stop / %-target rule set (volscan/config.py) fits their current volatility.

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

from volscan.classify import band, fitness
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
                r["band"] = band(r["stop_in_atr"])
                r["fitness"] = fitness(r)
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
    print("\n=== Stop distance in ATRs (1.5% / ATR%). SWEET band = 2.5-6 ===")
    piv = out.pivot(index="coin", columns="tf", values="stop_in_atr").reindex(columns=tfs)
    print(piv.round(1).to_string())

    print("\n=== Trend-conditional win % (EMA20/50 filter, first-touch, ties=loss) ===")
    piv = out.pivot(index="coin", columns="tf", values="trend_win_pct").reindex(columns=tfs)
    print(piv.round(0).to_string())

    print("\n=== Stopped-then-target-hit-anyway rate % (the SL-hunt pain) ===")
    piv = out.pivot(index="coin", columns="tf", values="hunt_rate_pct").reindex(columns=tfs)
    print(piv.round(0).to_string())

    print("\n=== Median bars for the stop/target bracket to resolve (first touch, unconditional) ===")
    piv = out.pivot(index="coin", columns="tf", values="ft_med_bars").reindex(columns=tfs)
    print(piv.round(0).to_string())

    cols = ["coin", "tf", "band", "fitness", "stop_in_atr", "atr_pct_now", "atr_ratio_now_vs_med",
            "bar_range_ge_stop_pct", "trend_win_pct", "hunt_rate_pct", "ft_med_bars", "trend_n"]
    print("\n=== TOP 20 token/timeframe pairs by fitness ===")
    print(out.sort_values("fitness", ascending=False)[cols].head(20).round(2).to_string(index=False))

    print("\n=== Best timeframe per coin ===")
    best = out.sort_values("fitness", ascending=False).groupby("coin").head(1)
    print(best.sort_values("fitness", ascending=False)[cols].round(2).to_string(index=False))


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
