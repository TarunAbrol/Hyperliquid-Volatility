"""Minimal Hyperliquid public-info client with on-disk CSV cache."""
import time
from pathlib import Path

import pandas as pd
import requests

from .config import TF_MINUTES

INFO_URL = "https://api.hyperliquid.xyz/info"
MAX_CANDLES = 5000  # API hard cap per request
# Hyperliquid allows ~1200 request-weight per minute per IP and candleSnapshot costs 20,
# so ~60 candle requests/min. Space requests to stay under it.
REQUEST_SPACING_S = 1.1
DATA_DIR = Path(__file__).resolve().parent.parent / "data"


def _post(payload: dict, retries: int = 6) -> list | dict:
    """POST to the info endpoint with exponential backoff on 429 / transient errors."""
    last_err = None
    for attempt in range(retries):
        try:
            r = requests.post(INFO_URL, json=payload, timeout=30)
            if r.status_code == 429:
                last_err = RuntimeError("HTTP 429 rate limited")
                time.sleep(min(30, 2 ** attempt))
                continue
            r.raise_for_status()
            return r.json()
        except requests.RequestException as e:
            last_err = e
            time.sleep(min(30, 1.5 * 2 ** attempt))
    raise RuntimeError(f"Hyperliquid info request failed after {retries} attempts: {last_err}")


def fetch_candles(coin: str, interval: str, n: int = MAX_CANDLES) -> pd.DataFrame:
    """Return the most recent `n` candles (<= 5000) as a DataFrame indexed by UTC open time."""
    n = min(n, MAX_CANDLES)
    now_ms = int(time.time() * 1000)
    # never ask for a window starting before the exchange existed (the API rejects it with 422)
    start_ms = max(now_ms - n * TF_MINUTES[interval] * 60_000, 1_600_000_000_000)
    raw = _post({
        "type": "candleSnapshot",
        "req": {"coin": coin, "interval": interval, "startTime": start_ms, "endTime": now_ms},
    })
    if not raw:
        return pd.DataFrame(columns=["open", "high", "low", "close", "volume", "trades"])
    df = pd.DataFrame(raw)
    df = df.rename(columns={"t": "ts", "o": "open", "h": "high", "l": "low", "c": "close", "v": "volume", "n": "trades"})
    for c in ["open", "high", "low", "close", "volume"]:
        df[c] = df[c].astype(float)
    df["ts"] = pd.to_datetime(df["ts"], unit="ms", utc=True)
    df = df.set_index("ts")[["open", "high", "low", "close", "volume", "trades"]].sort_index()
    # drop the still-forming last candle
    return df.iloc[:-1]


def load_candles(coin: str, interval: str, refresh: bool = True) -> pd.DataFrame:
    """Fetch and cache candles. With refresh=False, serve from cache if present."""
    DATA_DIR.mkdir(exist_ok=True)
    path = DATA_DIR / f"{coin}_{interval}.csv"
    if not refresh and path.exists():
        return pd.read_csv(path, index_col=0, parse_dates=True)
    df = fetch_candles(coin, interval)
    df.to_csv(path)
    return df


def all_mids() -> dict[str, float]:
    return {k: float(v) for k, v in _post({"type": "allMids"}).items()}


def meta_and_ctx() -> pd.DataFrame:
    """Per-asset context: funding, open interest, 24h volume, mark price."""
    meta, ctx = _post({"type": "metaAndAssetCtxs"})
    rows = []
    for u, c in zip(meta["universe"], ctx):
        rows.append({
            "coin": u["name"],
            "max_leverage": u["maxLeverage"],
            "funding_hr_pct": float(c["funding"]) * 100,  # Hyperliquid funding is paid hourly
            "open_interest": float(c["openInterest"]),
            "day_ntl_vlm": float(c["dayNtlVlm"]),
            "mark": float(c["markPx"]),
        })
    return pd.DataFrame(rows).set_index("coin")
