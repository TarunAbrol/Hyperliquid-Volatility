# Volatility Classification for a Fixed %-Stop Rule Set

> **Rule change, 19 Oct 2026.** Target reduced from 1.5% to **1.0%**; stop stays **1.5%**
> (reward:risk 1:1.5). Consequences, with the same fee assumptions as below:
> a win pays $45.50 net, a loss costs $79.50 net, so the **break-even win rate is 64% with
> taker orders and 61% with maker orders**, up from 53%. The stop analysis in this document
> (bands, home timeframes, the SWEET rule) is unchanged because the stop did not change. The
> first-touch numbers (trend win %, hunt rate, bars to resolve) were recomputed with the 1.0%
> target; the 1% target is reached faster, so win rates rise a little, but not by enough to
> offset the higher break-even. The entry edge required is now materially larger: aim for a
> 70%+ direction hit rate on starred pairs. The analysis below is kept as written for the
> original 1:1 rules.



Scan date: 11 Oct 2026. Data: Hyperliquid perps, last 5000 candles per coin per timeframe
(5m ≈ 17 days, 15m ≈ 52 days, 30m ≈ 104 days, 1h ≈ 208 days, 4h ≈ 833 days).

## 1. What the rule set really is

Fixed 1.5% stop, 1.5% target, $5000 notional means every trade risks $75 to make $75.

Fees at Hyperliquid base tier are 0.045% taker and 0.015% maker per side. A taker-in,
taker-out round trip costs $4.50, so a win pays $70.50 and a loss costs $79.50.
Break-even win rate is **53%** with taker entries, **52%** with limit (maker) entries. Funding is
paid hourly and is negligible at the holding times below (around $0.06 per hour on $5000).

The important part: **a fixed percentage stop is a volatility filter in disguise.** Your trend
read lives on some timeframe. If 1.5% is smaller than two or three normal bars on that
timeframe, the stop is sitting inside the noise and gets taken by ordinary wiggles even when the
trend is correct. If 1.5% is twenty normal bars, the target takes half a day and you are no longer
trading the structure you read. Neither case is "wrong trend". Both are wrong timeframe for this
token's current volatility. That is the problem this system attacks.

## 2. The metric: stop distance in ATRs

For every coin and timeframe the scanner computes

    stop_in_atr = 1.5% / ATR(14)% of that timeframe

and classifies it:

| band | stop_in_atr | meaning |
|---|---|---|
| TOO_HOT | < 1.5 | one ordinary bar can take the stop; do not trade this pair on this TF |
| TIGHT | 1.5 – 2.5 | only clean trends survive; expect frequent hunts |
| SWEET | 2.5 – 6 | stop is outside normal noise, target reachable in roughly 5–40 bars |
| SLOW | 6 – 12 | target needs a long run; you are really trading the next TF up |
| DEAD | > 12 | 1.5% is irrelevant to this TF's structure; move up |

Backed by three empirical checks on the same candles:

- **bar_range_ge_stop_pct**: share of bars whose own high-low range is at least 1.5%.
- **hunt_rate_pct**: with a plain EMA20/EMA50 trend filter, of the trades that were stopped, the
  share where price still reached the original target afterwards. This is your exact complaint,
  measured.
- **trend_win_pct**: target-first rate of those trend-filtered trades (ties counted as losses).

## 3. What the first scan says

### 3a. Your pain is real and it is concentrated on alts at 1h and 4h

Share of stopped trend trades that reached the target anyway (hunt rate, %):

| coin | 5m | 15m | 30m | 1h | 4h |
|---|---|---|---|---|---|
| BTC | 6 | 34 | 45 | 55 | 76 |
| ETH | 9 | 42 | 48 | 63 | 82 |
| SOL | 34 | 54 | 57 | 71 | 82 |
| HYPE | 41 | 68 | 70 | 78 | 91 |
| LINK | 55 | 68 | 68 | 72 | 86 |
| ENA | 71 | 86 | 82 | 86 | 92 |
| FARTCOIN | 67 | 79 | 85 | 86 | 95 |
| PUMP | 84 | 89 | 86 | 87 | 93 |
| LIT | 67 | 85 | 84 | 89 | 95 |

On the 4h, 75–98% of bars on most alts have a range above 1.5% by themselves. A 1.5% stop on a
4h chart is a coin flip inside a single candle. **No coin in the universe fits 1.5% on the 4h, ever
(0% of history in the SWEET band).** Drop the 4h from the menu for this rule set.

At 1h, the stop is TOO_HOT more than half the time for AAVE, ENA, FARTCOIN, HYPE, LIT, NEAR, ONDO,
PUMP, SUI, TAO, TRUMP, UNI, VVV, ZEC and kPEPE. Only BTC, ETH, BNB, SOL, XRP and LINK are
reasonable 1h candidates, and even those drift into TIGHT in normal volatility.

### 3b. The trend filter alone has no edge at this scale

Trend-conditional win rates sit at 44–56% across the whole grid, clustering at 50%. A symmetric
1:1 bracket on a trend defined by moving averages is a coin flip, before fees. The edge has to come
from the entry (your discretionary structure read), and the scanner's job is to make sure the stop
does not destroy that edge. Expect to need a genuine 55–60% entry hit rate to be comfortably
profitable after the 53% break-even.

### 3c. The "home timeframe" of each coin

Percentage of the sample during which 1.5% sat in the SWEET band:

| group | coins | home TF | note |
|---|---|---|---|
| Majors | BTC | 30m–1h (67% / 60%) | 5m and 15m are DEAD/SLOW: a 1.5% move takes 12+ hours |
| | ETH, SOL, XRP, BNB | 15m–30m (57–70%) | 1h workable in quiet regimes |
| | LINK | 15m–30m (64% / 51%) | |
| Mid-vol alts | AAVE, ADA, XMR, kPEPE, HYPE, DOGE, SUI, TAO, TRUMP, ONDO | 5m–15m | 30m only when vol is compressed; 1h almost never |
| Hot alts | ARB, ENA, FARTCOIN, LIT, NEAR, UNI, VVV, ZEC | 5m only (65–78%) | 15m is TOO_HOT 30–60% of the time |
| Does not fit | PUMP | none | TOO_HOT 14% of the time even on 5m; 68% on 15m |

### 3d. Volatility is compressed right now, so today's table is shifted

Current ATR is 0.3–0.6 times its multi-month median on almost every coin (ARB and NEAR are the
exceptions, running at or above normal). That is why today's live ranking shows LINK, HYPE,
kPEPE and SOL as SWEET on the 30m and ONDO, SUI, TAO on the 15m. When volatility expands back to
normal those pairs step down one timeframe. This is the core argument for a live scanner rather
than a static list: **the right timeframe for a token moves with its volatility regime.**

Today's top live fits (fitness score, stop_in_atr):
LINK 30m (66, 4.0), SUI 15m (64, 3.8), kPEPE 30m (63, 3.6), ONDO 15m (59, 3.3), TAO 15m (58, 3.8),
HYPE 30m (58, 3.6), SOL 30m (57, 4.8), XMR 30m (56, 3.4), XRP 1h (56, 3.5), AAVE 15m (56, 4.6).

## 4. Recommendations

Keeping your rules exactly as they are:

1. **Trade a coin only on a timeframe where it is SWEET right now AND that timeframe is its home
   (≥ 40% of history SWEET).** The first condition fixes today's regime, the second stops you
   from trading a compressed-vol anomaly that snaps back mid-trade.
2. **Never use the 4h with 1.5%.** For 1h, restrict to BTC, ETH, BNB, SOL, XRP, LINK and only when
   stop_in_atr ≥ 2.5.
3. **Avoid PUMP, and treat LIT, ENA, VVV, FARTCOIN, NEAR, ARB as 5m-only.** On anything higher
   the stop is inside one bar's range a third to a half of the time.
4. **Enter on pullbacks, not breakouts.** The ATR tells you how much room the stop has in price.
   On a breakout entry the stop sits where the noise is. On a pullback entry to structure the stop
   sits behind structure with ATR room to spare. Same 1.5%, very different hunt rate.
5. **Use limit entries.** Drops break-even from 53% to 52%. Also matters for TRUMP, kPEPE, BNB,
   LINK and FARTCOIN, which do only $1–4M a day on Hyperliquid; market orders of $5000 will slip.
6. **Log stop_in_atr at every entry you take.** After 50–100 trades, your own hit rate by band
   will show whether 2.5 is the right lower bound for your style or whether it should be 3.
7. **If one rule can flex, flex notional, not the stop.** Keep risk at $75, set the stop at 3 ATR
   of the entry TF, and size notional = 75 / stop%. That single change makes every coin tradable on
   every timeframe and removes the problem outright. It is the industry-standard answer to exactly
   this complaint; the fixed-% version is strictly a subset of it. Stated for completeness; the
   system above works without it.

## 5. System roadmap

Phase 1 (done, this repo): batch scanner over 25 coins × 5 TFs, CSV + console tables, band
history.

Phase 2: live loop. Re-scan every 5 minutes on 5m/15m, every 15 on 30m/1h. Alert when a
coin/TF enters or leaves SWEET on its home TF, and when ATR ratio crosses 1.0 (regime change).
Simple HTML dashboard with the grid colour-coded by band.

Phase 3: trade journal join. Record your entries (coin, TF, side, time). The system attaches
stop_in_atr, band and ATR ratio at entry and reports win rate and hunt rate per band. This is
what calibrates the bands to you instead of to an EMA filter.

Phase 4: context filters. Time-of-day ATR profile (US open and funding hour spikes), trend
strength per TF (Kaufman efficiency ratio or ADX) to prefer coins that are trending on the home TF,
funding and open-interest extremes as a caution flag.

## 6. Sources

- Hyperliquid fee tiers: [Dwellir fees explained](https://www.dwellir.com/blog/hyperliquid-fees-explained),
  [eco.com fee guide](https://eco.com/support/en/articles/15191998-hyperliquid-fees-explained-maker-taker-funding-and-withdrawal-in-2026),
  [OneKey fee structure](https://onekey.so/blog/ecosystem/hyperliquid-fee-structure-how-to-optimize-trading-costs-45c553).
- ATR vs fixed stops: [UCLouvain thesis on stop-loss backtesting](https://thesis.dial.uclouvain.be/entities/masterthesis/61e583f3-a6f1-4765-8174-dbb333b07590),
  [LuxAlgo ATR stop distance](https://www.luxalgo.com/library/concept/atr-based-stop-distance.md),
  [Why your stop-loss is a measurement problem](https://algorithmictoken.substack.com/p/why-your-stop-loss-is-a-measurement).
  Vendor numbers in these are unsourced; the figures in this document come from the scan itself.
