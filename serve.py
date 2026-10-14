"""Run the hosted app locally (same code as Vercel, state kept in dashboard/store/).

    python serve.py            # http://127.0.0.1:8000
    python serve.py 8080
"""
import importlib.util
import os
import sys
from http.server import ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parent
os.environ.pop("BLOB_READ_WRITE_TOKEN", None)   # force the local file store

spec = importlib.util.spec_from_file_location("api_index", ROOT / "api" / "index.py")
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)

port = int(sys.argv[1]) if len(sys.argv) > 1 else 8000
print(f"serving on http://127.0.0.1:{port}  (Ctrl+C to stop)")
ThreadingHTTPServer(("127.0.0.1", port), mod.handler).serve_forever()
