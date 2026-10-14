# Hosting on Vercel (free Hobby plan)

The hosted app is `api/index.py`. It serves the same dashboard, keeps its state in Vercel Blob,
and refreshes itself in four short chunks whenever someone opens the page and the data is older
than 5 minutes. Nothing runs when nobody is looking, which is what keeps it inside the free plan.

## One-time setup (about 5 minutes, all in the browser)

1. **Import the repo.** Go to https://vercel.com/new, pick *Import Git Repository*, choose
   `deltabond37-tech/Hyperliquid-Volatility`. Framework preset: **Other**. Leave build settings
   empty. Click **Deploy**. The first build takes 2 to 3 minutes (it installs pandas).
2. **Add a Blob store.** In the new project: *Storage* tab → *Create Database* → **Blob** → any
   name → *Connect to project*.
3. **Give the function the store's token.** Newer stores only inject `BLOB_STORE_ID`, and the
   Python SDK needs the static token. Open the store page, click the **.env.local** tab in the
   Quickstart box, and copy the value of `BLOB_READ_WRITE_TOKEN` (starts with `vercel_blob_rw_`).
   Then *Project Settings* → *Environment Variables* → *Add*: key `BLOB_READ_WRITE_TOKEN`, paste
   the value, all environments → *Save*.
4. **Redeploy once** so the function picks up the token: *Deployments* → latest → *Redeploy*.
5. Open the project URL (something like `https://hyperliquid-volatility.vercel.app`). The first
   open shows the baseline grid behind a progress bar for about a minute while it fetches live
   candles, then the live grid appears. After that, opens are instant and it re-fetches only
   when the data is older than 5 minutes.

Check `https://<your-url>/api/state` at any time: it reports the last update time, the data
age in seconds, and whether the store is Vercel Blob or local files.

## Day to day

- **Open the URL.** If the data is older than 5 minutes it refreshes by itself with a progress bar.
  A page left open re-checks every minute, so it stays live. **Refresh now** forces it.
- **Changing the code.** Edit locally, test with `python serve.py` (same code, state in
  `dashboard/store/`), then:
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
- Free-plan Blob usage: a refresh writes about 0.8 MB and a page open reads about 0.45 MB, well
  inside the free allowance at a few dozen opens a day.
- Telegram alerts are not part of the hosted version; they need a background schedule, which is
  a Pro feature. `live.py` still provides them if you ever run it on a VPS.
