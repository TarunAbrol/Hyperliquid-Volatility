"""On-demand refresh: how volatile every coin/timeframe is RIGHT NOW. Lean, ~90 seconds, no
background process.

    python now.py            # refresh 5m/15m/30m/1h/4h for all coins, print essentials, open dashboard
    python now.py --no-open  # don't launch the browser
    python now.py --full     # heavy 5000-bar pass for all pairs (~3 min). Run weekly: it rebuilds
                             # the history baseline (each pair's multi-month ATR median).

Lean passes fetch a short window (600 bars) per pair, which is enough for the current ATR. The
"vs normal" comparison uses the multi-month ATR median from reports/scan_full.csv, the output of
the last --full pass. The hosted app (api/index.py) runs the same pipeline; see volscan/pipeline.py.
"""
import argparse
import os
import sys
from datetime import datetime, timezone

import pandas as pd

from volscan import alerts, dashboard, mtf, pipeline, series as hist
from volscan.config import TIMEFRAMES, UNIVERSE

REPORTS = pipeline.ROOT / "reports"


def print_essentials(t: pd.DataFrame) -> None:
    fresh = t[~t["stale"]]
    now = datetime.now(timezone.utc).strftime("%H:%M UTC %d %b")
    one_h = fresh[fresh["tf"] == "1h"].dropna(subset=["atr_pct_now"])
    compressed = int((one_h["atr_ratio_now_vs_med"] < 1).sum())
    print(f"\n===== ESSENTIALS  {now}  |  1h volatility below its median on {compressed}/{len(one_h)} coins =====")

    print("\nATR % OF PRICE  (current ATR(14); small number = vs its multi-month median)")
    tfs = [tf for tf in TIMEFRAMES if tf in set(fresh["tf"])]
    print(f"  {'coin':10s}" + "".join(f"{tf:>14s}" for tf in tfs))
    for coin, g in fresh.groupby("coin"):
        by = g.set_index("tf")
        cells = []
        for tf in tfs:
            if tf in by.index and pd.notna(by.at[tf, "atr_pct_now"]):
                cells.append(f"{by.at[tf, 'atr_pct_now']:7.2f}% {by.at[tf, 'atr_ratio_now_vs_med']:4.2f}x")
            else:
                cells.append(f"{'-':>14s}")
        print(f"  {coin:10s}" + "".join(f"{c:>14s}" for c in cells))

    top = one_h.sort_values("atr_pct_now", ascending=False).head(8)
    print("\nMOST VOLATILE  (1h ATR % of price)")
    print("  " + (", ".join(f"{r.coin} {r.atr_pct_now:.2f}%" for r in top.itertuples(index=False)) or "none"))

    exp = fresh[fresh["regime"] == "EXPANDED"].sort_values("atr_ratio_now_vs_med", ascending=False)
    print("\nEXPANDED  (ATR at least 1.4x its median)")
    print("  " + (", ".join(f"{r.coin} {r.tf} {r.atr_ratio_now_vs_med:.2f}x" for r in exp.itertuples(index=False)) or "none"))

    comp = fresh[fresh["regime"] == "COMPRESSED"].sort_values("atr_ratio_now_vs_med")
    print("\nCOMPRESSED  (ATR below 0.7x its median)")
    print("  " + (", ".join(f"{r.coin} {r.tf} {r.atr_ratio_now_vs_med:.2f}x" for r in comp.itertuples(index=False)) or "none"))
    print()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--full", action="store_true", help="heavy 5000-bar pass, rebuilds the history baseline")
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
        pairs = pipeline.live_pairs(args.coins)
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
