# Volatility List

Scanner that tells you, for each Hyperliquid perp in your universe, **which timeframe a fixed
1.5% stop actually fits right now**, and how badly that stop has historically been "hunted"
(stopped, then price went to target anyway) on each timeframe.

**Current rules (since 19 Oct 2026):** stop 1.5%, target 1.0%, reward:risk 1:1.5, $5000 notional.
Break-even win rate after fees is about 64% with taker orders, 61% with maker orders. Both
numbers live in `volscan/config.py` and everything else derives from them.

See [PROPOSAL.md](PROPOSAL.md) for the diagnosis, the findings from the first scan and the roadmap.

## Requirements

- Python 3.10 or newer, with `pip install -r requirements.txt` (requests, pandas, numpy).
- Internet access to `api.hyperliquid.xyz`. Public endpoint, no account or API key needed.
- Optional: a Telegram bot (free) or a Discord webhook for push alerts. See `.env.example`.

## On-demand mode (lean, no background process)

```
python now.py          # ~70 s: refreshes 5m/15m/30m/1h for all coins, prints ESSENTIALS, opens dashboard
python now.py --quick  # ~15 s: only each coin's home timeframes
python now.py --full   # ~4 min: rebuilds the history baseline (reports/scan_full.csv). Run about weekly.
run_now.bat            # Windows double-click for the default
```

The lean pass fetches 600 bars per pair, enough for the live numbers (ATR now, stop distance,
sweep rate). The history numbers (home timeframes, hunt rates, ATR medians) come from the last
`--full` pass. 4h cells are shown dimmed from the full scan because 1.5% never fits the 4h anyway.

The console prints four lists: **TRADE NOW** (SWEET on a home TF, ranked), **WATCH** (SWEET only
because volatility is compressed), **AVOID** (inside the noise on every TF), **EXPANDING** (1h
ATR above its median: step down one timeframe). The dashboard gets the same data.

## Hosted on Vercel (free plan, refresh on open)

`api/index.py` serves the dashboard from Vercel Blob state and refreshes it in four short chunks
whenever the page is opened and the data is older than 5 minutes. Pushing to GitHub redeploys.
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
2. Re-classifies every coin/timeframe, works out each coin's **home timeframe** (the TF where
   the 1.5% stop has sat in the SWEET band for at least 40% of history) and flags
   **tradeable** = SWEET right now on a home TF.
3. Sends alerts when a pair becomes tradeable, stops being tradeable, or a coin's 1h volatility
   crosses its multi-month median (regime change). Alerts always go to the console and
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

- Each cell: big number = how many current ATRs fit inside 1.5%. Colour = band. Small number =
  current ATR vs its median (below 1 = volatility compressed, the table will shift down a
  timeframe when it normalises).
- Yellow outline = that coin's home timeframe. ★ = tradeable now.
- Right panel: tradeable list ranked by fitness, regime per coin, recent alerts.
- Hover a cell for the sweep rate, hunt rate, trend win rate and median bars to resolve.
- **Sparkline** under each number: recent history of the stop distance, green strip = SWEET zone.
  **Click a cell** for the full chart: stop distance on a log scale with every band shaded, plus a
  second chart of volatility versus that coin's normal (dashed line = normal). Hover for values.
- **BTC volatility by timeframe** panel at the top: five scrollable charts (15m, 1h, 4h, 24h,
  1 week) of BTC's ATR as a percent of price over the full history Hyperliquid has (about 7 weeks
  of 15m, 7 months of 1h, 2 years of 4h, and daily/weekly back to 2020). Shading shows how the
  1.5% stop fits that timeframe at that ATR level (green = SWEET), the dashed line is the median
  of the whole history. Drag to scroll back in time, mouse wheel to zoom, double-click to reset,
  range buttons apply to all five. Hover for the exact date, ATR% and stop distance. Rebuilt on
  every refresh from `volscan/mtf.py`; the coin and timeframes are set in `volscan/config.py`.
- **Overall volatility** panel: per timeframe, the median across all coins of
  ATR-now versus ATR-normal. Below the dashed 1.0 line the market is quieter than usual, and
  cells will shift left (to lower timeframes) when it returns to normal.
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
| `stop_in_atr` | 1.5% / `atr_pct_now`. How many "normal bars" of room the stop has. The key number. |
| `band` | TOO_HOT <1.5, TIGHT 1.5-2.5, SWEET 2.5-6, SLOW 6-12, DEAD >12 |
| `atr_ratio_now_vs_med` | current ATR vs its median over the sample. <1 = volatility compressed vs normal |
| `bar_range_ge_stop_pct` | % of bars whose own high-low range is >= 1.5% (a single bar can take the stop) |
| `ft_med_bars` | median bars until price first touches +1.5% or -1.5% from a close |
| `trend_win_pct` | with a simple EMA20/EMA50 trend filter, % of first-touch outcomes that hit target first |
| `hunt_rate_pct` | of trend trades that were stopped, % where price still reached the target afterwards |
| `sweet_hist_pct` | % of the sample where this coin/TF sat in SWEET. Defines the home TF |
| `home_tf`, `is_home`, `tradeable` | live mode only: home TF per coin, whether this TF is a home, SWEET on a home TF |
| `fitness` | 0-100 composite used for ranking; see `volscan/classify.py` |
| `funding_hr_pct`, `day_ntl_vlm` | live context from the exchange |

## Layout

```
now.py                on-demand lean refresh + ESSENTIALS printout (+ --full baseline rebuild)
live.py               live loop for hosting: schedule, alerts, dashboard
scan.py               batch research scan
run_now.bat           Windows one-click: now.py
run_live.bat          Windows one-click: live loop
.env.example          alert credentials template
volscan/config.py     rules (1.5/1.5, $5000), universe, timeframes
volscan/hl_client.py  Hyperliquid info API + CSV cache + rate-limit spacing
volscan/metrics.py    ATR, first-touch simulation, trend-conditional stats, band history
volscan/classify.py   bands + fitness score
volscan/alerts.py     console / log / Telegram / webhook delivery
volscan/dashboard.py  HTML renderer
dashboard/            index.html + state.json (generated)
reports/              scan_latest.csv, alerts.log, band_history.csv
```
