"""Live volatility scanner.

Keeps re-fetching Hyperliquid candles on a per-timeframe schedule, re-classifies every
coin/timeframe pair, alerts on changes that matter, and rewrites dashboard/index.html.

    python live.py            # run forever (Ctrl+C to stop)
    python live.py --once     # one full cycle, then exit (good for a cron/Task Scheduler job)
    python live.py --tfs 5m 15m 30m 1h

Alerts (console + reports/alerts.log always; Telegram/webhook if configured in .env):
  TRADEABLE   a coin became SWEET on its home timeframe
  LEFT        a coin left SWEET on its home timeframe
  REGIME      a coin's 1h ATR crossed its multi-month median (vol expanding / compressing)
"""
import argparse
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd

from volscan import alerts, dashboard, series as hist
from volscan.classify import band, fitness
from volscan.config import TIMEFRAMES, UNIVERSE
from volscan.hl_client import REQUEST_SPACING_S, fetch_candles, meta_and_ctx
from volscan.metrics import summarize

ROOT = Path(__file__).resolve().parent
REPORTS = ROOT / "reports"

# how often each timeframe is re-fetched (seconds)
REFRESH_S = {"5m": 300, "15m": 300, "30m": 900, "1h": 900, "4h": 3600}
HOME_MIN_SWEET_PCT = 40.0     # a TF is a coin's "home" if >= this % of history sat in SWEET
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
                r["band"] = band(r["stop_in_atr"])
                r["fitness"] = fitness(r)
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
        # home timeframe: the TF where this coin has historically fit the stop most often
        best = t.loc[t.groupby("coin")["sweet_hist_pct"].idxmax(), ["coin", "tf"]]
        home_tf = dict(zip(best["coin"], best["tf"]))
        t["home_tf"] = t["coin"].map(home_tf)
        t["is_home"] = t["sweet_hist_pct"] >= HOME_MIN_SWEET_PCT
        t["tradeable"] = (t["band"] == "SWEET") & t["is_home"]
        return t.sort_values(["coin", "tf"]).reset_index(drop=True)

    # ---- alerts -----------------------------------------------------------------------
    def diff_alerts(self, cur: pd.DataFrame) -> list[str]:
        out = []
        if self.prev is None:
            trade = cur[cur["tradeable"]].sort_values("fitness", ascending=False)
            names = ", ".join(f"{r.coin} {r.tf} ({r.stop_in_atr:.1f} ATR)" for r in trade.itertuples())
            out.append(f"SCANNER START. Tradeable now: {names or 'none'}")
            return out
        p = self.prev.set_index(["coin", "tf"])
        for r in cur.itertuples(index=False):
            key = (r.coin, r.tf)
            if key not in p.index:
                continue
            was = p.loc[key]
            if r.tradeable and not was["tradeable"]:
                out.append(f"TRADEABLE {r.coin} {r.tf}: stop = {r.stop_in_atr:.1f} ATR (was {was['band']}), "
                           f"ATR {r.atr_pct_now:.2f}%, {r.atr_ratio_now_vs_med:.2f}x median, fitness {r.fitness:.0f}")
            elif was["tradeable"] and not r.tradeable:
                out.append(f"LEFT {r.coin} {r.tf}: now {r.band} ({r.stop_in_atr:.1f} ATR)")
            if r.tf == "1h":
                a, b = was["atr_ratio_now_vs_med"], r.atr_ratio_now_vs_med
                if a < 1.0 <= b:
                    out.append(f"REGIME {r.coin}: 1h volatility expanding past its median ({b:.2f}x). "
                               f"Expect home TF to step down.")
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
        trade = cur[cur["tradeable"]].sort_values("fitness", ascending=False)
        print(f"{datetime.now(timezone.utc):%H:%M:%S} tradeable: "
              + (", ".join(f"{r.coin} {r.tf}" for r in trade.itertuples()) or "none")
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
