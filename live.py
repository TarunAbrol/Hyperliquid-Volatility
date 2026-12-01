"""Live volatility scanner.

Keeps re-fetching Hyperliquid candles on a per-timeframe schedule, re-classifies every
coin/timeframe pair, alerts on changes that matter, and rewrites dashboard/index.html.

    python live.py            # run forever (Ctrl+C to stop)
    python live.py --once     # one full cycle, then exit (good for a cron/Task Scheduler job)
    python live.py --tfs 5m 15m 30m 1h

Alerts (console + reports/alerts.log always; Telegram/webhook if configured in .env):
  EXPANDED    a coin/timeframe's ATR rose to 1.4x its multi-month median or more
  CALMED      it dropped back below that
  REGIME      a coin's 1h ATR crossed its multi-month median (vol expanding / compressing)
"""
import argparse
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd

from volscan import alerts, dashboard, series as hist
from volscan.classify import regime
from volscan.config import TIMEFRAMES, UNIVERSE
from volscan.hl_client import REQUEST_SPACING_S, fetch_candles, meta_and_ctx
from volscan.metrics import summarize

ROOT = Path(__file__).resolve().parent
REPORTS = ROOT / "reports"

# how often each timeframe is re-fetched (seconds)
REFRESH_S = {"5m": 300, "15m": 300, "30m": 900, "1h": 900, "4h": 3600}
TICK_S = 60


class Scanner:
    def __init__(self, coins, tfs):
        self.coins = coins
        self.tfs = tfs
        self.rows: dict[tuple[str, str], dict] = {}
        self.last_fetch: dict[tuple[str, str], float] = {}
        self.prev: pd.DataFrame | None = None
        self.ctx: pd.DataFrame | None = None
        self.ctx_time = 0.0
        self.series: dict[str, dict] = {}

    # ---- data -------------------------------------------------------------------------
    def due(self, now: float):
        return [(c, tf) for c in self.coins for tf in self.tfs
                if now - self.last_fetch.get((c, tf), 0) >= REFRESH_S[tf]]

    def refresh(self, pairs):
        for i, (coin, tf) in enumerate(pairs, 1):
            try:
                df = fetch_candles(coin, tf)
                if len(df) < 300:
                    continue
                r = {"coin": coin, "tf": tf}
                r.update(summarize(df, tf))
                r["regime"] = regime(r["atr_ratio_now_vs_med"])
                r["as_of"] = df.index[-1].isoformat()
                self.rows[(coin, tf)] = r
                self.series[hist.key(coin, tf)] = hist.build(df, r["atr_pct_med"])
                self.last_fetch[(coin, tf)] = time.time()
            except Exception as e:
                print(f"  {coin} {tf}: {e}", file=sys.stderr, flush=True)
            if i % 25 == 0:
                print(f"  fetched {i}/{len(pairs)}", flush=True)
            time.sleep(REQUEST_SPACING_S)
        if time.time() - self.ctx_time > 300:
            try:
                self.ctx = meta_and_ctx()
                self.ctx_time = time.time()
            except Exception as e:
                print(f"  context fetch failed: {e}", file=sys.stderr, flush=True)

    # ---- table ------------------------------------------------------------------------
    def table(self) -> pd.DataFrame:
        t = pd.DataFrame(list(self.rows.values()))
        if t.empty:
            return t
        if self.ctx is not None:
            t = t.join(self.ctx[["funding_hr_pct", "day_ntl_vlm"]], on="coin")
        return t.sort_values(["coin", "tf"]).reset_index(drop=True)

    # ---- alerts -----------------------------------------------------------------------
    def diff_alerts(self, cur: pd.DataFrame) -> list[str]:
        out = []
        if self.prev is None:
            exp = cur[cur["regime"] == "EXPANDED"].sort_values("atr_ratio_now_vs_med", ascending=False)
            names = ", ".join(f"{r.coin} {r.tf} ({r.atr_ratio_now_vs_med:.2f}x)" for r in exp.itertuples())
            out.append(f"SCANNER START. Expanded now: {names or 'none'}")
            return out
        p = self.prev.set_index(["coin", "tf"])
        for r in cur.itertuples(index=False):
            key = (r.coin, r.tf)
            if key not in p.index:
                continue
            was = p.loc[key]
            if r.regime == "EXPANDED" and was["regime"] != "EXPANDED":
                out.append(f"EXPANDED {r.coin} {r.tf}: ATR {r.atr_pct_now:.2f}% = {r.atr_ratio_now_vs_med:.2f}x "
                           f"its median (was {was['regime']})")
            elif was["regime"] == "EXPANDED" and r.regime != "EXPANDED":
                out.append(f"CALMED {r.coin} {r.tf}: ATR {r.atr_pct_now:.2f}% = {r.atr_ratio_now_vs_med:.2f}x, now {r.regime}")
            if r.tf == "1h":
                a, b = was["atr_ratio_now_vs_med"], r.atr_ratio_now_vs_med
                if a < 1.0 <= b:
                    out.append(f"REGIME {r.coin}: 1h volatility expanding past its median ({b:.2f}x).")
                elif b < 1.0 <= a:
                    out.append(f"REGIME {r.coin}: 1h volatility compressed below median ({b:.2f}x).")
        return out

    # ---- one cycle ---------------------------------------------------------------------
    def cycle(self, force_all=False) -> pd.DataFrame:
        now = time.time()
        pairs = [(c, tf) for c in self.coins for tf in self.tfs] if force_all else self.due(now)
        if pairs:
            print(f"{datetime.now(timezone.utc):%H:%M:%S} refreshing {len(pairs)} pairs...", flush=True)
            self.refresh(pairs)
        cur = self.table()
        if cur.empty:
            return cur
        for msg in self.diff_alerts(cur):
            alerts.send(msg)
        self.prev = cur
        REPORTS.mkdir(exist_ok=True)
        cur.to_csv(REPORTS / "scan_latest.csv", index=False)
        if force_all:
            # full-history baseline that now.py (lean mode) merges its live numbers into
            cur.to_csv(REPORTS / "scan_full.csv", index=False)
        all_series = hist.merge(self.series)
        self.series = {}
        path = dashboard.write(cur, alerts.recent(), all_series)
        exp = cur[cur["regime"] == "EXPANDED"].sort_values("atr_ratio_now_vs_med", ascending=False)
        print(f"{datetime.now(timezone.utc):%H:%M:%S} expanded: "
              + (", ".join(f"{r.coin} {r.tf}" for r in exp.itertuples()) or "none")
              + f"  | dashboard: {path}", flush=True)
        return cur


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--once", action="store_true", help="one full cycle then exit")
    ap.add_argument("--tfs", nargs="+", default=TIMEFRAMES)
    ap.add_argument("--coins", nargs="+", default=UNIVERSE)
    args = ap.parse_args()

    print(f"alert channels: {', '.join(alerts.channels())}", flush=True)
    s = Scanner(args.coins, args.tfs)
    s.cycle(force_all=True)
    if args.once:
        return
    try:
        while True:
            time.sleep(TICK_S)
            s.cycle()
    except KeyboardInterrupt:
        print("stopped")


if __name__ == "__main__":
    main()
