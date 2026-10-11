"""Alert delivery: console + alerts.log always; Telegram and/or a generic webhook when configured.

Configuration is read from environment variables, or from a `.env` file in the project root:
    TELEGRAM_BOT_TOKEN=123456:ABC...
    TELEGRAM_CHAT_ID=987654321
    ALERT_WEBHOOK_URL=https://discord.com/api/webhooks/...   (any URL accepting {"content": text})
"""
import os
from datetime import datetime, timezone
from pathlib import Path

import requests

ROOT = Path(__file__).resolve().parent.parent
LOG_PATH = ROOT / "reports" / "alerts.log"


def _load_dotenv(path: Path = ROOT / ".env") -> None:
    if not path.exists():
        return
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))


_load_dotenv()

TELEGRAM_TOKEN = os.environ.get("TELEGRAM_BOT_TOKEN", "")
TELEGRAM_CHAT = os.environ.get("TELEGRAM_CHAT_ID", "")
WEBHOOK_URL = os.environ.get("ALERT_WEBHOOK_URL", "")


def channels() -> list[str]:
    out = ["console", "log"]
    if TELEGRAM_TOKEN and TELEGRAM_CHAT:
        out.append("telegram")
    if WEBHOOK_URL:
        out.append("webhook")
    return out


def send(text: str) -> None:
    ts = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    line = f"[{ts}] {text}"
    print(line, flush=True)
    LOG_PATH.parent.mkdir(exist_ok=True)
    with LOG_PATH.open("a", encoding="utf-8") as f:
        f.write(line + "\n")
    if TELEGRAM_TOKEN and TELEGRAM_CHAT:
        try:
            requests.post(
                f"https://api.telegram.org/bot{TELEGRAM_TOKEN}/sendMessage",
                json={"chat_id": TELEGRAM_CHAT, "text": text},
                timeout=10,
            )
        except requests.RequestException as e:
            print(f"  telegram send failed: {e}", flush=True)
    if WEBHOOK_URL:
        try:
            requests.post(WEBHOOK_URL, json={"content": text}, timeout=10)
        except requests.RequestException as e:
            print(f"  webhook send failed: {e}", flush=True)


def recent(n: int = 30) -> list[str]:
    if not LOG_PATH.exists():
        return []
    lines = LOG_PATH.read_text(encoding="utf-8").splitlines()
    return lines[-n:][::-1]
