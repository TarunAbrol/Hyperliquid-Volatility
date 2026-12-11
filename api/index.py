"""Hosted dashboard (Vercel Python function). All routes are rewritten here by vercel.json.

The function keeps no state between requests: no Blob store, no database. The browser holds the
last refreshed page (localStorage), so a reopen is instant, and drives each refresh itself:

GET  /                      dashboard from the weekly baseline; the page swaps in the browser's
                            saved copy if it has one, and refreshes when that is older than STALE_S
GET  /api/refresh?chunk=i   live metrics for one chunk of coin/timeframe pairs (i = 0..N_CHUNKS-1),
                            returned to the browser: {"rows": [...], "series": {...}}
POST /api/assemble          body {"rows": [...], "series": {...}, "mtf": {...} | null}: merges the
                            live rows into the baseline, rebuilds the BTC panel, returns the HTML
GET  /api/state             small JSON: baseline age, chunk count
GET  /health                liveness
"""
import json
import math
import sys
import traceback
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler
from pathlib import Path
from urllib.parse import parse_qs, urlparse

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from volscan import dashboard, mtf, pipeline  # noqa: E402

N_CHUNKS = 5                # 125 coin/timeframe pairs, about 25 per chunk
STALE_S = 300
MAX_BODY = 4_000_000        # Vercel caps request bodies at 4.5 MB


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _clean(o):
    """NaN and inf as null: the browser parses these responses, and JSON.parse rejects NaN."""
    if isinstance(o, float):
        return o if math.isfinite(o) else None
    if isinstance(o, dict):
        return {k: _clean(v) for k, v in o.items()}
    if isinstance(o, (list, tuple)):
        return [_clean(v) for v in o]
    return o


def _json(o) -> str:
    return json.dumps(_clean(o), allow_nan=False)


def _render(table, series, updated, mtf_data) -> str:
    return dashboard.render(table, [], series, hosted=True, updated=updated,
                            n_chunks=N_CHUNKS, stale_s=STALE_S, mtf=mtf_data)


def page_html() -> str:
    """Baseline-only page. Its script swaps in the browser's saved live copy, or starts a refresh."""
    table = pipeline.assemble(pipeline.load_baseline(), [], with_ctx=False)
    return _render(table, {}, None, None)


def refresh_chunk(i: int) -> dict:
    base = pipeline.load_baseline()
    parts = pipeline.chunks(pipeline.live_pairs(), N_CHUNKS)
    if i < 0 or i >= len(parts):
        return {"error": f"chunk must be 0..{len(parts) - 1}"}
    rows, series = pipeline.fetch_live(parts[i], pipeline.medians(base))
    return {"chunk": i, "pairs": len(parts[i]), "rows": rows, "series": series}


def assemble(body: dict) -> dict:
    rows = body.get("rows") or []
    series = body.get("series") or {}
    table = pipeline.assemble(pipeline.load_baseline(), rows)
    try:
        mtf_data = mtf.build()
    except Exception as e:  # the BTC panel is secondary; keep the copy the browser already had
        print(f"  mtf build failed: {e}", file=sys.stderr)
        mtf_data = body.get("mtf")
    updated = _now_iso()
    return {"updated": updated, "fresh_pairs": len(rows),
            "html": _render(table, series, updated, mtf_data)}


def route(raw: str) -> tuple[str, dict]:
    """(path, query) for a request. vercel.json sends every path to this function and passes the
    visited path as ?__path=..., because depending on the runtime the function itself sees either
    the visited path or its own path (/api/index)."""
    u = urlparse(raw)
    q = parse_qs(u.query)
    path = (q.pop("__path", None) or [u.path])[0] or "/"
    if path in ("/api/index", "/api/index.py", "/index.html"):
        path = "/"
    return path, q


class handler(BaseHTTPRequestHandler):
    def _send(self, status: int, body: str | bytes, ctype: str = "application/json; charset=utf-8"):
        if isinstance(body, str):
            body = body.encode("utf-8")
        self.send_response(status)
        self.send_header("content-type", ctype)
        self.send_header("cache-control", "no-store")
        self.send_header("content-length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _fail(self, e: Exception):  # surface the cause to the page instead of a blank 500
        return self._send(500, json.dumps({"error": f"{type(e).__name__}: {e}",
                                           "trace": traceback.format_exc()[-1500:]}))

    def do_GET(self):
        path, q = route(self.path)
        try:
            if path == "/":
                return self._send(200, page_html(), "text/html; charset=utf-8")
            if path == "/api/refresh":
                i = int(q.get("chunk", ["0"])[0])
                return self._send(200, _json(refresh_chunk(i)))
            if path == "/api/state":
                return self._send(200, json.dumps({
                    "storage": "none (the browser keeps the last refreshed page)",
                    "n_chunks": N_CHUNKS, "stale_s": STALE_S,
                    "baseline_age_days": pipeline.baseline_age_days(),
                }))
            if path == "/health":
                return self._send(200, json.dumps({"ok": True}))
            return self._send(404, json.dumps({"error": "not found", "path": path}))
        except Exception as e:
            return self._fail(e)

    def do_POST(self):
        path, _ = route(self.path)
        try:
            if path != "/api/assemble":
                return self._send(404, json.dumps({"error": "not found", "path": path}))
            n = int(self.headers.get("content-length") or 0)
            if n <= 0 or n > MAX_BODY:
                return self._send(413, json.dumps({"error": f"body must be 1..{MAX_BODY} bytes, got {n}"}))
            return self._send(200, _json(assemble(json.loads(self.rfile.read(n)))))
        except Exception as e:
            return self._fail(e)

    def log_message(self, fmt, *args):  # quieter function logs
        sys.stderr.write("%s - %s\n" % (self.address_string(), fmt % args))
