"""Trading rule constants and token universe."""

STOP_PCT = 1.5          # fixed stop distance in % of price
TARGET_PCT = 1.0        # fixed target distance in % of price (reward:risk = 1:1.5 since 19 Oct 2026)
NOTIONAL_USD = 5000     # fixed position size
TAKER_FEE_PCT = 0.045   # Hyperliquid base-tier taker fee per side (%)
MAKER_FEE_PCT = 0.015   # Hyperliquid base-tier maker fee per side (%)


def breakeven_win_rate(stop_pct: float = STOP_PCT, target_pct: float = TARGET_PCT,
                       fee_per_side_pct: float = TAKER_FEE_PCT) -> float:
    """Win rate (%) at which the rule set breaks even after fees on both sides."""
    loss = stop_pct + 2 * fee_per_side_pct
    win = target_pct - 2 * fee_per_side_pct
    return loss / (win + loss) * 100


BREAKEVEN_WR = breakeven_win_rate()                      # taker in, taker out
BREAKEVEN_WR_MAKER = breakeven_win_rate(fee_per_side_pct=MAKER_FEE_PCT)
REWARD_RISK = f"1:{STOP_PCT / TARGET_PCT:g}" if STOP_PCT >= TARGET_PCT else f"{TARGET_PCT / STOP_PCT:g}:1"

TIMEFRAMES = ["5m", "15m", "30m", "1h", "4h"]

UNIVERSE = [
    "BTC", "ETH", "HYPE", "SOL", "ZEC", "XRP", "PUMP", "LIT", "NEAR", "ENA",
    "FARTCOIN", "DOGE", "AAVE", "UNI", "SUI", "XMR", "TAO", "TRUMP", "kPEPE",
    "VVV", "BNB", "LINK", "ARB", "ADA", "ONDO",
]

TF_MINUTES = {"1m": 1, "3m": 3, "5m": 5, "15m": 15, "30m": 30, "1h": 60, "2h": 120, "4h": 240,
              "8h": 480, "12h": 720, "1d": 1440, "3d": 4320, "1w": 10080}

# Multi-timeframe volatility panel for the market leader
MTF_COIN = "BTC"
MTF_TFS = [("15m", "15 min"), ("1h", "1 hour"), ("4h", "4 hour"), ("1d", "24 hour"), ("1w", "1 week")]
