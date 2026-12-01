"""Token universe, timeframes and volatility settings. No trading rules: the dashboard
measures volatility only (ATR as % of price and how it compares with each pair's own normal)."""

ATR_N = 14              # ATR length in bars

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
