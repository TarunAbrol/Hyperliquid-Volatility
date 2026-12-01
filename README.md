# Volatility List

Scanner that shows, for each Hyperliquid perp in your universe and each timeframe (5m to 4h),
**how volatile it is right now**: ATR(14) as a % of price, and how that compares with the pair's
own multi-month normal (compressed, quiet, normal, active, expanded).

There are no trading rules in the tool (since 1 Dec 2026). It used to measure everything against
a fixed 1.5% stop; that logic is gone, and the numbers are pure volatility.
[PROPOSAL.md](PROPOSAL.md) is the original stop-fitting proposal, kept for history.

## Requirements

- Python 3.10 or newer, with `pip install -r requirements.txt` (requests, pandas, numpy).
- Internet access to `api.hyperliquid.xyz`. Public endpoint, no account or API key needed.
- Optional: a Telegram bot (free) or a Discord webhook for push alerts. See `.env.example`.

## On-demand mode (lean, no background process)

```
python now.py          # ~90 s: refreshes 5m/15m/30m/1h/4h for all coins, prints ESSENTIALS, opens dashboard
python now.py --full   # ~3 min: rebuilds the history baseline (reports/scan_full.csv). Run about weekly.
run_now.bat            # Windows double-click for the default
```

The lean pass fetches 600 bars per pair, enough for the current ATR and bar ranges. The
"normal" each pair is compared with (its multi-month ATR median) comes from the last `--full`
pass, which a GitHub Action reruns every Sunday.

The console prints a coin x timeframe grid of ATR % (with x-normal), then **MOST VOLATILE** (1h
ATR %), **EXPANDED** (ATR at least 1.4x normal) and **COMPRESSED** (below 0.7x normal). The
dashboard gets the same data.

## Hosted on Vercel (free plan, refresh on open)

`api/index.py` serves the dashboard from Vercel Blob state and refreshes it in five short chunks
whenever the page is opened and the data is older than 5 minutes. If the Blob store cannot be
read, the page still loads with the weekly baseline and a warning instead of an error. Pushing to GitHub redeploys.
Setup steps and day-to-day use are in [DEPLOY.md](DEPLOY.md). Run the same app locally with
`python serve.py` (state in `dashboard/store/`).

## Live mode (always-on loop with alerts, for a VPS)

```
python live.py                 # runs forever; Ctrl+C stops it
python live.py --once          # one full pass then exit (for Task Scheduler / cron)
run_live.bat                   # Windows: installs deps, opens the dashboard, starts the loop
```

What it does every minute:

1. Re-fetches the timeframes that are due (5m and 15m every 5 min, 30m and 1h every 15 min,
   4h hourly). A full pass is 125 requests spaced ~1.1s apart to stay under Hyperliquid's rate
   limit, so the first pass takes about 2.5 minutes; later passes are faster.
2. Recomputes ATR % and the regime (ATR vs its multi-month median) of every coin/timeframe.
3. Sends alerts when a pair becomes EXPANDED (ATR at least 1.4x normal), calms down again, or a
   coin's 1h volatility crosses its multi-month median. Alerts always go to the console and
   `reports/alerts.log`; add Telegram / webhook credentials in `.env` for push.
4. Rewrites `dashboard/index.html` (self-contained, refreshes itself every 60s; just open the
   file in a browser) and `dashboard/state.json`, and updates `reports/scan_latest.csv`.

### Where to run it

| option | how | notes |
|---|---|---|
| This PC | double-click `run_live.bat`, or `python live.py` in a terminal | Simplest. Stops when the PC sleeps; disable sleep or use the scheduled option. |
| Windows Task Scheduler | task running `python live.py --once` every 5 minutes | Survives reboots. Dashboard and alerts still update; you lose nothing except in-memory transition detection across runs (alerts.log keeps history). |
| Cheap VPS / Raspberry Pi | `nohup python live.py &` or a systemd service | Always on. Serve the dashboard with `python -m http.server 8080` from `dashboard/` and open `http://<ip>:8080` from your phone. Push alerts via Telegram. |

### Reading the dashboard

- Each cell: big number = current ATR(14) as % of price (how far price typically moves in one
  bar). Small number = that ATR vs its multi-month median. Colour = regime: COMPRESSED <0.7x,
  QUIET 0.7-0.9x, NORMAL 0.9-1.1x, ACTIVE 1.1-1.4x, EXPANDED 1.4x and up.
- Right panel: coins ranked by 1h ATR %, regime per coin, recent alerts.
- Hover a cell for the normal ATR and the typical / 95th-percentile single-bar range.
- **Sparkline** under each number: recent history of ATR vs normal, grey strip = normal.
  **Click a cell** for the full chart: ATR % over time (dashed = median), plus ATR vs normal with
  the regimes shaded. Hover for values.
- **BTC volatility by timeframe** panel at the top: five scrollable charts (15m, 1h, 4h, 24h,
  1 week) of BTC's ATR as a percent of price over the full history Hyperliquid has (about 7 weeks
  of 15m, 7 months of 1h, 2 years of 4h, and daily/weekly back to 2020). Shading shows the regime
  relative to the median (blue quiet, grey normal, red expanded), the dashed line is the median
  of the whole history. Drag to scroll back in time, mouse wheel to zoom, double-click to reset,
  range buttons apply to all five. Hover for the exact date, ATR % and x-median. Rebuilt on
  every refresh from `volscan/mtf.py`; the coin and timeframes are set in `volscan/config.py`.
- **Overall volatility** panel: per timeframe, the median across all coins of
  ATR-now versus ATR-normal. Below the dashed 1.0 line the market is quieter than usual.
- History windows come from the data each run fetches: lean runs give about 2 days on 5m,
  6 on 15m, 12 on 30m and 25 on 1h; a `--full` run extends them to the full 5000-bar sample.
  Series persist in `dashboard/series.json`, so pairs a lean run skips keep their last history.

## Batch mode (one-off research scan)

```
python scan.py                   # fetch fresh candles for all 25 coins x 5 TFs, print tables, save CSV
python scan.py --cached          # recompute from data/ without hitting the API
python scan.py --coins HYPE SOL --tfs 15m 30m
```

Outputs:

- `reports/scan_latest.csv` and a timestamped copy. One row per coin/timeframe.
- `data/<COIN>_<tf>.csv` raw candle cache (last 5000 bars per pair).

## Columns

| column | meaning |
|---|---|
| `atr_pct_now` | ATR(14) of the last bar, as % of price |
| `atr_pct_med` | median ATR % over the full 5000-bar sample (the pair's "normal") |
| `atr_ratio_now_vs_med` | `atr_pct_now` / `atr_pct_med`. <1 = compressed vs normal, >1 = expanded |
| `regime` | COMPRESSED <0.7, QUIET 0.7-0.9, NORMAL 0.9-1.1, ACTIVE 1.1-1.4, EXPANDED >=1.4 |
| `bar_range_med_pct`, `bar_range_p95_pct` | median and 95th-percentile single-bar high-low range, % of price |
| `funding_hr_pct`, `day_ntl_vlm` | live context from the exchange |

## Layout

```
now.py                on-demand lean refresh + ESSENTIALS printout (+ --full baseline rebuild)
live.py               live loop for hosting: schedule, alerts, dashboard
scan.py               batch research scan
run_now.bat           Windows one-click: now.py
run_live.bat          Windows one-click: live loop
.env.example          alert credentials template
volscan/config.py     universe, timeframes, ATR length
volscan/hl_client.py  Hyperliquid info API + CSV cache + rate-limit spacing
volscan/metrics.py    ATR %, bar ranges
volscan/classify.py   volatility regimes (ATR vs its median)
volscan/alerts.py     console / log / Telegram / webhook delivery
volscan/dashboard.py  HTML renderer
dashboard/            index.html + state.json (generated)
reports/              scan_latest.csv, alerts.log, band_history.csv
```
