"""Small JSON document store for the hosted app.

BlobStore  - Vercel Blob via its REST API; used when BLOB_READ_WRITE_TOKEN is set (Vercel injects it
             once a Blob store is connected to the project).
LocalStore - files under dashboard/store/; used for local development (python serve.py).
"""
import json
import os
import time
from pathlib import Path

import requests

ROOT = Path(__file__).resolve().parent.parent
BLOB_API = "https://blob.vercel-storage.com"
BLOB_API_VERSION = "11"


class LocalStore:
    """File store. Persistent on a normal machine; on a read-only deployment (Vercel without a
    Blob token) it falls back to the temp dir, which does not survive between invocations."""
    persistent = True

    def __init__(self, directory: Path = ROOT / "dashboard" / "store"):
        self.dir = directory
        try:
            self.dir.mkdir(parents=True, exist_ok=True)
        except OSError:
            import tempfile
            self.dir = Path(tempfile.gettempdir()) / "volatility-list-store"
            self.dir.mkdir(parents=True, exist_ok=True)
            self.persistent = False

    def get(self, name: str):
        p = self.dir / name
        if not p.exists():
            return None
        return json.loads(p.read_text(encoding="utf-8"))

    def put(self, name: str, obj) -> None:
        (self.dir / name).write_text(json.dumps(obj, separators=(",", ":")), encoding="utf-8")

    def describe(self) -> str:
        return f"local files in {self.dir}" + ("" if self.persistent else " (temporary, not persistent)")


class BlobStore:
    persistent = True

    def __init__(self, token: str, prefix: str = "volatility-list/"):
        self.token = token
        self.prefix = prefix
        self._urls: dict[str, str] = {}

    def _headers(self, **extra) -> dict:
        h = {"authorization": f"Bearer {self.token}", "x-api-version": BLOB_API_VERSION}
        h.update(extra)
        return h

    def _resolve_url(self, name: str) -> str | None:
        if name in self._urls:
            return self._urls[name]
        r = requests.get(BLOB_API, params={"prefix": self.prefix + name, "limit": 1},
                         headers=self._headers(), timeout=15)
        r.raise_for_status()
        blobs = r.json().get("blobs", [])
        if not blobs:
            return None
        self._urls[name] = blobs[0]["url"]
        return self._urls[name]

    def get(self, name: str):
        url = self._resolve_url(name)
        if not url:
            return None
        # Authenticated read: required for private stores, harmless for public ones.
        headers = self._headers(**{"cache-control": "no-cache"})
        r = requests.get(url, params={"v": int(time.time())}, headers=headers, timeout=20)
        if r.status_code == 404:
            self._urls.pop(name, None)
            return None
        if r.status_code in (401, 403):
            # some private-store setups serve content only through the API host
            r = requests.get(BLOB_API, params={"url": url, "download": "1"}, headers=self._headers(), timeout=20)
        if r.status_code >= 400:
            raise RuntimeError(f"Blob GET {name} failed: {r.status_code} {r.text[:300]}")
        return r.json()

    def put(self, name: str, obj) -> None:
        body = json.dumps(obj, separators=(",", ":")).encode("utf-8")
        r = requests.put(
            f"{BLOB_API}/{self.prefix}{name}", data=body,
            headers=self._headers(**{
                "x-content-type": "application/json",
                "x-add-random-suffix": "0",
                "x-allow-overwrite": "1",
                "x-cache-control-max-age": "60",
            }),
            timeout=30,
        )
        if r.status_code >= 400:
            raise RuntimeError(f"Blob PUT {name} failed: {r.status_code} {r.text[:300]}")
        self._urls[name] = r.json().get("url") or r.json().get("downloadUrl")

    def describe(self) -> str:
        return "Vercel Blob"


def blob_token() -> str | None:
    """BLOB_READ_WRITE_TOKEN, or any prefixed variant Vercel may inject (e.g. MYSTORE_BLOB_READ_WRITE_TOKEN)."""
    token = os.environ.get("BLOB_READ_WRITE_TOKEN")
    if token:
        return token
    for k, v in os.environ.items():
        if k.endswith("BLOB_READ_WRITE_TOKEN") and v:
            return v
    return None


def blob_env_names() -> list[str]:
    """Names (never values) of environment variables that look storage-related, for diagnostics."""
    return sorted(k for k in os.environ if "BLOB" in k.upper())


def get_store():
    token = blob_token()
    return BlobStore(token) if token else LocalStore()
