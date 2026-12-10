# Hosting on Vercel (free Hobby plan)

The hosted app is `api/index.py`. It serves the same dashboard and refreshes itself in five short
chunks whenever the page is open, visible, and the data is older than 5 minutes. It uses no
storage: the browser keeps the last refreshed page (localStorage), so reopening is instant, and
there is no Blob or database quota to run out. Nothing runs when nobody is looking.

## One-time setup (about 5 minutes, all in the browser)

1. **Import the repo.** Go to https://vercel.com/new, pick *Import Git Repository*, choose
   `TarunAbrol/Hyperliquid-Volatility`. Framework preset: **Other**. Leave build settings
   empty. Click **Deploy**. The first build takes 2 to 3 minutes (it installs pandas).
2. Open the project URL (something like `https://hyperliquid-volatility.vercel.app`). The first
   open shows the baseline grid behind a progress bar for about a minute while it fetches live
   candles, then the live grid appears. After that, opens are instant and it re-fetches only
   when the data is older than 5 minutes.

Check `https://<your-url>/api/state` at any time: it reports the baseline age and the refresh
settings. The age of the live data is shown on the page itself.

## Day to day

- **Open the URL.** If the data is older than 5 minutes it refreshes by itself with a progress bar.
  A page left open re-checks every minute while it is visible, so it stays live; a background tab
  waits until you switch back to it. **Refresh now** forces it.
- **Changing the code.** Edit locally, test with `python serve.py` (same code), then:
  ```
  git add -A
  git commit -m "what changed"
  git push
  ```
  Vercel rebuilds and the hosted app updates within 2 to 3 minutes. Nothing else to do.
- **History baseline.** A GitHub Action (`.github/workflows/baseline.yml`) runs
  `python now.py --full` every Sunday, commits the new `reports/scan_full.csv` and pushes,
  which triggers a redeploy. You can run it by hand from the repo's *Actions* tab
  (*weekly-baseline* → *Run workflow*). Nothing local is needed for this.

## Limits worth knowing

- Each refresh chunk is about 20 seconds of function time; the function limit is set to 60.
- Hyperliquid's rate limit is per IP, and Vercel's outbound IPs are shared. The client backs off
  on 429s, so a chunk may occasionally take longer. If a chunk fails, the overlay shows the
  error and the previous data stays on screen.
- 4h cells and the history-based numbers come from the baseline and only change on the weekly
  rebuild (or whenever you push a new `reports/scan_full.csv`).
- Each browser keeps its own copy: a phone and a laptop each refresh on their first open.
- Telegram alerts are not part of the hosted version; they need a background schedule, which is
  a Pro feature. `live.py` still provides them if you ever run it on a VPS.
