"""Hosted dashboard (Vercel Python function). All routes are rewritten here by vercel.json.

GET  /                      dashboard rendered from the stored state (baseline-only if none yet);
                            the page itself triggers a refresh when the data is older than STALE_S
GET  /api/refresh?chunk=i   refresh one chunk of coin/timeframe pairs (i = 0..N_CHUNKS-1);
                            the last chunk assembles the table, stores it and returns the new HTML
GET  /api/state             small JSON with the last update time and age
GET  /health                liveness
"""
import json
import os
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
from volscan.store import blob_env_names, blob_token, get_store  # noqa: E402

N_CHUNKS = 5                # 125 coin/timeframe pairs, about 25 per chunk
STALE_S = 300
PARTIAL_MAX_AGE_S = 1800   # ignore chunk results older than this when assembling


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _age_s(iso: str | None) -> float | None:
    if not iso:
        return None
    return (datetime.now(timezone.utc) - datetime.fromisoformat(iso)).total_seconds()


def current_table(store):
    state = store.get("state.json")
    if state and state.get("rows"):
        return pipeline.table_from_records(state["rows"]), state.get("updated")
    base = pipeline.load_baseline()
    return pipeline.assemble(base, [], with_ctx=False), None


NO_STORAGE_NOTICE = ("Storage token missing, so live data cannot be kept between visits. "
                     "In Vercel: open the Blob store → '.env.local' tab → copy the BLOB_READ_WRITE_TOKEN value → "
                     "Project Settings → Environment Variables → add BLOB_READ_WRITE_TOKEN → Redeploy. "
                     "Until then this page shows the history baseline only.")


def page_html(store) -> str:
    notice = NO_STORAGE_NOTICE if (os.environ.get("VERCEL") and not store.persistent) else None
    auto = store.persistent
    try:
        table, updated = current_table(store)
        series = store.get("series.json") or {}
        mtf_data = store.get("mtf.json")
    except Exception as e:  # storage down: still show the baseline grid instead of a raw error
        print(f"store read failed: {e}", file=sys.stderr)
        table, updated = pipeline.assemble(pipeline.load_baseline(), [], with_ctx=False), None
        series, mtf_data, auto = {}, None, False
        notice = (f"Storage read failed, so this page shows the weekly history baseline only and live "
                  f"refresh is paused. Check the Blob store in the Vercel dashboard. Details: {e}")
    return dashboard.render(table, [], series, hosted=True, updated=updated,
                            n_chunks=N_CHUNKS, stale_s=STALE_S, notice=notice,
                            auto_refresh=auto, mtf=mtf_data)


def refresh_chunk(store, i: int) -> dict:
    base = pipeline.load_baseline()
    parts = pipeline.chunks(pipeline.live_pairs(), N_CHUNKS)
    if i < 0 or i >= len(parts):
        return {"error": f"chunk must be 0..{len(parts) - 1}"}
    rows, series = pipeline.fetch_live(parts[i], pipeline.medians(base))
    store.put(f"partial_{i}.json", {"t": _now_iso(), "rows": rows, "series": series})
    if i < len(parts) - 1:
        return {"done": False, "chunk": i, "pairs": len(parts[i]), "next": i + 1}

    all_rows, all_series = [], {}
    for j in range(len(parts)):
        p = store.get(f"partial_{j}.json") or {}
        age = _age_s(p.get("t"))
        if age is None or age > PARTIAL_MAX_AGE_S:
            continue
        all_rows += p.get("rows", [])
        all_series.update(p.get("series", {}))
    old_series = store.get("series.json") or {}
    old_series.update(all_series)
    table = pipeline.assemble(base, all_rows)
    updated = _now_iso()
    store.put("state.json", {"updated": updated, "rows": json.loads(table.to_json(orient="records"))})
    store.put("series.json", old_series)
    try:
        mtf_data = mtf.build()
        store.put("mtf.json", mtf_data)
    except Exception as e:  # the BTC panel is secondary; keep the last good copy
        print(f"  mtf build failed: {e}", file=sys.stderr)
        mtf_data = store.get("mtf.json")
    html = dashboard.render(table, [], old_series, hosted=True, updated=updated,
                            n_chunks=N_CHUNKS, stale_s=STALE_S, mtf=mtf_data)
    return {"done": True, "chunk": i, "updated": updated, "fresh_pairs": len(all_rows), "html": html}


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

    def do_GET(self):
        u = urlparse(self.path)
        q = parse_qs(u.query)
        try:
            store = get_store()
            if u.path in ("/", "/index.html"):
                return self._send(200, page_html(store), "text/html; charset=utf-8")
            if u.path == "/api/refresh":
                if os.environ.get("VERCEL") and not store.persistent:
                    return self._send(200, json.dumps({"error": NO_STORAGE_NOTICE}))
                i = int(q.get("chunk", ["0"])[0])
                return self._send(200, json.dumps(refresh_chunk(store, i)))
            if u.path == "/api/state":
                state = store.get("state.json") or {}
                return self._send(200, json.dumps({
                    "updated": state.get("updated"), "age_s": _age_s(state.get("updated")),
                    "rows": len(state.get("rows", [])), "store": store.describe(),
                    "persistent": store.persistent,
                    "blob_token_present": bool(blob_token()),
                    "blob_env_names": blob_env_names(),
                    "vercel_env": os.environ.get("VERCEL_ENV"),
                    "baseline_age_days": pipeline.baseline_age_days(),
                }))
            if u.path == "/health":
                return self._send(200, json.dumps({"ok": True}))
            return self._send(404, json.dumps({"error": "not found"}))
        except Exception as e:  # surface the cause to the page instead of a blank 500
            return self._send(500, json.dumps({"error": f"{type(e).__name__}: {e}",
                                               "trace": traceback.format_exc()[-1500:]}))

    def log_message(self, fmt, *args):  # quieter function logs
        sys.stderr.write("%s - %s\n" % (self.address_string(), fmt % args))
