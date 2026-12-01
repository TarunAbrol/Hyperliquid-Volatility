"""Small JSON document store for the hosted app.

BlobStore  - Vercel Blob through the official `vercel` Python SDK. Needs BLOB_READ_WRITE_TOKEN
             (the Python SDK has no identity-based auth yet, so the token must be set as a
             project environment variable; see DEPLOY.md). Works with private and public stores.
LocalStore - files under dashboard/store/; used for local development (python serve.py).
"""
import json
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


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

    def __init__(self, token: str, prefix: str = "volatility-list/", access: str | None = None):
        from vercel.blob import BlobNotFoundError, get, put  # imported lazily: not needed locally
        self._get, self._put, self._notfound = get, put, BlobNotFoundError
        self.token = token
        self.prefix = prefix
        self.access = access or os.environ.get("BLOB_ACCESS", "private")

    def _other(self) -> str:
        return "public" if self.access == "private" else "private"

    def get(self, name: str):
        path = self.prefix + name
        errors = []
        for access in (self.access, self._other()):
            try:
                r = self._get(path, access=access, token=self.token, use_cache=False)
            except self._notfound:
                return None
            except Exception as e:  # wrong access level for this store -> try the other one
                errors.append(f"{access}: {e}")
                continue
            if r is None:
                return None
            self.access = access
            return json.loads(r.content)
        raise RuntimeError(f"Blob GET {name} failed. " + " | ".join(errors))

    def put(self, name: str, obj) -> None:
        body = json.dumps(obj, separators=(",", ":")).encode("utf-8")
        path = self.prefix + name
        errors = []
        for access in (self.access, self._other()):
            try:
                self._put(path, body, access=access, content_type="application/json",
                          overwrite=True, cache_control_max_age=60, token=self.token)
                self.access = access
                return
            except Exception as e:
                errors.append(f"{access}: {e}")
        raise RuntimeError(f"Blob PUT {name} failed. " + " | ".join(errors))

    def describe(self) -> str:
        return f"Vercel Blob ({self.access})"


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
