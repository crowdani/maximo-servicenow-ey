#!/usr/bin/env python3
"""Resilient Railway live apps. Serves the nine persona apps, the Geo map and a small JSON API on top of Maximo.

    python3 apps/server.py            # http://127.0.0.1:8780
    RR_PORT=9000 python3 apps/server.py

The Maximo API key stays in this process (read from maximo.env); the browser only ever talks to this server.
Every request reads or writes Maximo: this server keeps no state of its own beyond a 60 s statistics cache.
"""
import json
import mimetypes
import os
import re
import sys
import traceback
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlparse

sys.path.insert(0, str(Path(__file__).resolve().parent))
import mx  # noqa: E402
import rr  # noqa: E402
import geo  # noqa: E402

STATIC = Path(__file__).resolve().parent / "static"
DROP = ("_rowstamp", "localref", "href")


def slim(o):
    """Drop Maximo bookkeeping (internal hrefs, rowstamps, collection refs) before anything reaches the browser."""
    if isinstance(o, dict):
        return {k: slim(v) for k, v in o.items() if k not in DROP and not k.endswith("_collectionref")}
    if isinstance(o, list):
        return [slim(v) for v in o]
    return o


def portfolio():
    s = rr.stats()
    return {**s, "decisions": rr.invest_decisions()}


def assets():
    return [{"assetnum": r["assetnum"], "location": r["location"]} for r in rr.stats()["sections"]]


def doc_owner(kind, key):
    if kind == "event":
        return mx.href("mxapiincident", f'ticketid="{mx.ident(key)}" and class="INCIDENT"')
    if kind == "wo":
        return rr.wo_href(key)
    raise mx.MxError(404, "unknown document owner")


def doc(kind, key, did):
    url = f"{doc_owner(kind, key)}/doclinks/{mx.ident(did)}"
    return mx.download(url)


def need_admin(h):
    """Make / reset are for the signed-in administrator (the demo director), who may be acting as another persona."""
    if (h.headers.get("X-RR-Signed") or "").upper() != "CROW":
        raise mx.MxError(403, "only the administrator (Daniel Crow) can make or reset heat events: sign in as Daniel Crow")


# ---- routes: (method, regex) -> fn(match, query, body, user, handler)
GET, POST = [], []


def route(table, pattern):
    def deco(fn):
        table.append((re.compile("^" + pattern + "$"), fn))
        return fn
    return deco


@route(GET, r"/api/events")
def _(m, q, b, u, h): return rr.events()


@route(GET, r"/api/alerts")
def _(m, q, b, u, h): return rr.alerts()


@route(GET, r"/api/inbasket")
def _(m, q, b, u, h): return rr.inbasket(u)


@route(GET, r"/api/map/([\w.\-]+)")
def _(m, q, b, u, h):
    g = geo.track_map(m[1])
    if not g:
        raise mx.MxError(404, f"no NWR track geometry for {m[1]}")
    return g


@route(GET, r"/api/geo")
def _(m, q, b, u, h): return rr.geo_overview()


@route(GET, r"/api/geo/([\w.\-]+)")
def _(m, q, b, u, h): return rr.geo_view(m[1])


@route(GET, r"/api/network")
def _(m, q, b, u, h): return {"lines": geo.network(), "copyright": geo.COPYRIGHT}


@route(GET, r"/api/assets")
def _(m, q, b, u, h): return assets()


@route(GET, r"/api/event/([\w.\-]+)")
def _(m, q, b, u, h): return rr.event_bundle(m[1])


@route(GET, r"/api/plan/([\w.\-]+)")
def _(m, q, b, u, h): return rr.plan_view(m[1])


@route(GET, r"/api/wo/([\w.\-]+)")
def _(m, q, b, u, h): return rr.wo_view(m[1])


@route(GET, r"/api/tasks")
def _(m, q, b, u, h): return rr.my_tasks()


@route(GET, r"/api/deliver/([\w.\-]+)")
def _(m, q, b, u, h): return rr.deliver_view(m[1])


@route(GET, r"/api/reassess/([\w.\-]+)")
def _(m, q, b, u, h): return rr.reassess_view(m[1])


@route(GET, r"/api/closure/([\w.\-]+)")
def _(m, q, b, u, h): return rr.closure_view(m[1])


@route(GET, r"/api/stats")
def _(m, q, b, u, h): return {**rr.stats(), "proposals": rr.proposals()}


@route(GET, r"/api/portfolio")
def _(m, q, b, u, h): return portfolio()


@route(GET, r"/api/me")
def _(m, q, b, u, h): return {**rr.me(u), "maximo": mx.BASE, "site": mx.SITE, "org": mx.ORG}


@route(GET, r"/api/doc/(event|wo)/([\w.\-]+)/([\w.\-]+)")
def _(m, q, b, u, h):
    content, mime = doc(m[1], m[2], m[3])
    return ("raw", content, mime)


@route(POST, r"/api/event")
def _(m, q, b, u, h): return rr.raise_event(b.get("assetnum"), b.get("urgency", 2), b.get("text"), u)


@route(POST, r"/api/scenario")
def _(m, q, b, u, h): need_admin(h); return rr.make_event(b.get("assetnum"), b.get("peak", 53), b.get("limit", 48), b.get("urgency", 2), u)


@route(POST, r"/api/scenario/reset-all")
def _(m, q, b, u, h): need_admin(h); return rr.reset_all(u)


@route(POST, r"/api/event/([\w.\-]+)/reset")
def _(m, q, b, u, h): need_admin(h); return rr.reset_event(m[1], u)


@route(POST, r"/api/event/([\w.\-]+)/decide")
def _(m, q, b, u, h): return rr.decide(m[1], b.get("decision"), b.get("rationale"), b.get("requests"), u)


@route(POST, r"/api/event/([\w.\-]+)/note")
def _(m, q, b, u, h): return rr.note(m[1], b.get("text"), u)


@route(POST, r"/api/event/([\w.\-]+)/plan")
def _(m, q, b, u, h): return rr.create_plan(m[1], b, u)


@route(POST, r"/api/event/([\w.\-]+)/reassess")
def _(m, q, b, u, h): return rr.reassess(m[1], b.get("decision"), b.get("recommendation"), u)


@route(POST, r"/api/event/([\w.\-]+)/reinspect")
def _(m, q, b, u, h): return rr.reinspect(m[1], u)


@route(POST, r"/api/event/([\w.\-]+)/authorise")
def _(m, q, b, u, h): return rr.authorise(m[1], b.get("decision"), b.get("note"), u)


@route(POST, r"/api/event/([\w.\-]+)/close")
def _(m, q, b, u, h): return rr.close_event(m[1], u)


@route(POST, r"/api/wo/([\w.\-]+)/start")
def _(m, q, b, u, h): return rr.wo_start(m[1], u)


@route(POST, r"/api/wo/([\w.\-]+)/task")
def _(m, q, b, u, h): return rr.wo_task(m[1], b.get("taskid"), u)


@route(POST, r"/api/wo/([\w.\-]+)/measure")
def _(m, q, b, u, h): return rr.wo_measure(m[1], b.get("name"), b.get("phase"), b.get("value"), b.get("unit"), b.get("limit"), u)


@route(POST, r"/api/wo/([\w.\-]+)/material")
def _(m, q, b, u, h): return rr.wo_material(m[1], b.get("itemnum"), b.get("qty"), u)


@route(POST, r"/api/wo/([\w.\-]+)/labour")
def _(m, q, b, u, h): return rr.wo_labour(m[1], b.get("laborcode"), b.get("hours"), b.get("craft"), u)


@route(POST, r"/api/wo/([\w.\-]+)/defect")
def _(m, q, b, u, h): return rr.wo_defect(m[1], b.get("chainage"), b.get("text"), b.get("followup"), u)


@route(POST, r"/api/wo/([\w.\-]+)/exception")
def _(m, q, b, u, h): return rr.wo_exception(m[1], b.get("text"), u)


@route(POST, r"/api/wo/([\w.\-]+)/complete")
def _(m, q, b, u, h): return rr.wo_complete(m[1], b.get("signoff"), u)


@route(POST, r"/api/proposal")
def _(m, q, b, u, h): return rr.propose(b.get("levers"), b.get("note"), u, b.get("event"))


@route(POST, r"/api/invest")
def _(m, q, b, u, h): return rr.invest(b.get("assetnum"), b.get("decision"), b.get("cost"), b.get("rationale"), u)


class H(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    server_version = "RR/1.0"

    def log_message(self, fmt, *a):
        sys.stderr.write("%s %s\n" % (self.command, self.path))

    def send(self, status, body, ctype="application/json", extra=None):
        self.send_response(status)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        for k, v in (extra or {}).items():
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(body)

    def json(self, status, obj):
        self.send(status, json.dumps(slim(obj), default=str).encode())

    def static(self, path):
        rel = "index.html" if path in ("", "/") else path.lstrip("/")
        if rel.startswith("static/"):
            rel = rel[len("static/"):]
        f = (STATIC / rel).resolve()
        if STATIC not in f.parents or not f.is_file():
            return self.json(404, {"error": "not found"})
        ctype = mimetypes.guess_type(f.name)[0] or "application/octet-stream"
        if ctype.startswith("text/") or ctype in ("application/javascript", "application/json"):
            ctype += "; charset=utf-8"
        self.send(200, f.read_bytes(), ctype, {"Cache-Control": "no-cache"})

    def dispatch(self, table):
        u = urlparse(self.path)
        path, q = unquote(u.path), {k: v[0] for k, v in parse_qs(u.query).items()}
        n = int(self.headers.get("Content-Length") or 0)
        raw = self.rfile.read(n) if n else b""
        if self.command == "GET" and not path.startswith("/api/"):
            return self.static(path)
        user = (self.headers.get("X-RR-User") or "CROW").upper()
        try:
            for rx, fn in table:
                m = rx.match(path)
                if not m:
                    continue
                if self.command == "POST" and path.endswith("/photo"):
                    break
                body = json.loads(raw) if raw and "json" in (self.headers.get("Content-Type") or "") else {}
                out = fn(m, q, body, user, self)
                if isinstance(out, tuple) and out and out[0] == "raw":
                    return self.send(200, out[1], out[2])
                return self.json(200, out)
            if self.command == "POST":
                m = re.match(r"^/api/wo/([\w.\-]+)/photo$", path)
                if m:
                    mime = self.headers.get("Content-Type") or ""
                    out = rr.wo_photo(m[1], q.get("kind"), q.get("filename", "photo"), mime, raw)
                    return self.json(200, out)
            return self.json(404, {"error": f"no route {self.command} {path}"})
        except mx.MxError as e:
            return self.json(e.status if 400 <= e.status < 500 else 502, {"error": e.message, "code": e.code})
        except ValueError as e:
            return self.json(400, {"error": f"bad input: {e}"})
        except Exception as e:  # noqa: BLE001
            traceback.print_exc()
            return self.json(500, {"error": f"{type(e).__name__}: {e}"})

    def do_GET(self):
        self.dispatch(GET)

    def do_POST(self):
        self.dispatch(POST)


def main():
    port = int(os.environ.get("RR_PORT", "8780"))
    host = os.environ.get("RR_HOST", "127.0.0.1")          # 0.0.0.0 in the container
    srv = ThreadingHTTPServer((host, port), H)
    print(f"Resilient Railway apps on http://{host}:{port}  ->  Maximo {mx.BASE}  ({mx.ORG}/{mx.SITE})")
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
