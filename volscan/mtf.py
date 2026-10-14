"""Multi-timeframe volatility history for one coin (BTC by default): full available candle
history per timeframe, ATR as % of price, stored compactly for the scrollable dashboard panel.

Timestamps are stored as integer offsets from t0 in units of the candle step, which keeps the
JSON small while still allowing gaps.
"""
import json
import time
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd

from .classify import BANDS
from .config import MTF_COIN, MTF_TFS, STOP_PCT, TF_MINUTES
from .hl_client import REQUEST_SPACING_S, fetch_candles
from .metrics import atr_pct

LOCAL_PATH = Path(__file__).resolve().parent.parent / "dashboard" / "mtf.json"


def zones() -> list[dict]:
    """Band thresholds expressed in ATR% (so they can be drawn on an ATR% axis).
    band k in [lo, hi) ATRs  <=>  atr% in (STOP/hi, STOP/lo]."""
    out = []
    for lo, hi, name in BANDS:
        a_hi = STOP_PCT / lo if lo > 0 else None     # None = unbounded above
        a_lo = STOP_PCT / hi if hi != float("inf") else 0.0
        out.append({"name": name, "lo": a_lo, "hi": a_hi})
    return out


def build(coin: str = MTF_COIN, spacing: float = REQUEST_SPACING_S, log=None) -> dict:
    out = {"coin": coin, "updated": datetime.now(timezone.utc).isoformat(timespec="seconds"),
           "stop_pct": STOP_PCT, "zones": zones(), "tfs": {}, "labels": dict(MTF_TFS)}
    for tf, _label in MTF_TFS:
        try:
            df = fetch_candles(coin, tf, n=5000)
            a = atr_pct(df).dropna()
            if len(a) < 20:
                continue
            step = TF_MINUTES[tf] * 60_000
            # ms since epoch, independent of the index's storage unit (pandas 3 uses ms, 2 uses ns)
            ts = ((a.index.tz_convert("UTC") - pd.Timestamp(0, tz="UTC")) // pd.Timedelta(milliseconds=1)).to_numpy()
            t0 = int(ts[0])
            out["tfs"][tf] = {
                "t0": t0,
                "step": step,
                "t": [int(x) for x in (ts - t0) // step],
                "atr": [round(float(v), 4) for v in a.to_numpy()],
                "last_close": float(df["close"].iloc[-1]),
            }
            if log:
                log(f"  mtf {coin} {tf}: {len(a)} bars")
        except Exception as e:
            if log:
                log(f"  mtf {coin} {tf}: {e}")
        time.sleep(spacing)
    return out


def save_local(data: dict) -> Path:
    LOCAL_PATH.parent.mkdir(exist_ok=True)
    LOCAL_PATH.write_text(json.dumps(data, separators=(",", ":")), encoding="utf-8")
    return LOCAL_PATH


def load_local() -> dict | None:
    if LOCAL_PATH.exists():
        try:
            return json.loads(LOCAL_PATH.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            return None
    return None
