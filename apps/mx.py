"""Thin Maximo REST client for the Resilient Railway apps (server side only: the API key never reaches the browser).

Rules followed (ibm-maximo-suite skill): /api route + apikey header + x-public-uri, lean=1, named `properties` sets,
wsmethod:changeStatus for status changes, x-method-override PATCH + patchtype MERGE for updates.
"""
import os
import re
from pathlib import Path

import requests

ROOT = Path(__file__).resolve().parent.parent
requests.packages.urllib3.disable_warnings()


def env(name="maximo.env"):
    """Settings come from maximo.env when it exists (local run); real environment variables win (container run)."""
    e = {}
    if (ROOT / name).exists():
        for line in open(ROOT / name):
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                k, v = line.split("=", 1)
                e[k] = v.strip().strip("'\"")
    for k in ("MAXIMO_BASE_URL", "MAXIMO_APIKEY", "MAXIMO_SITE", "MAXIMO_ORG"):
        if os.environ.get(k):
            e[k] = os.environ[k]
    return e


MX = env()
BASE = MX["MAXIMO_BASE_URL"].rstrip("/")
SITE = MX.get("MAXIMO_SITE", "WALES")
ORG = MX.get("MAXIMO_ORG", "NWRAIL")
_KEY = MX["MAXIMO_APIKEY"]
_S = requests.Session()
_S.headers.update({"apikey": _KEY, "Accept": "application/json", "x-public-uri": BASE + "/api"})
_ID = re.compile(r"^[A-Za-z0-9._\-]+$")


class MxError(Exception):
    def __init__(self, status, message, code=""):
        super().__init__(message)
        self.status, self.message, self.code = status, message, code


def ident(v):
    """Validate a value before it goes into an oslc.where string."""
    v = str(v)
    if not _ID.match(v):
        raise MxError(400, f"invalid identifier: {v!r}")
    return v


def fix(h):
    """Rewrite an href that Maximo built with its internal host to the public base URL."""
    if not h:
        return h
    i = h.find("/maximo/")
    return BASE + h[i + len("/maximo"):] if i >= 0 else h


def _err(r):
    try:
        j = r.json()
    except ValueError:
        return r.status_code, r.text[:300], ""
    e = j.get("Error") or j.get("oslc:Error") or {}
    msg = e.get("message") or e.get("oslc:message") or str(j)[:300]
    code = e.get("reasonCode") or e.get("spi:reasonCode") or ""
    return r.status_code, re.sub(r"\s+", " ", msg)[:420], code


def call(method, url, params=None, body=None, headers=None, raw=None, timeout=90):
    if url.startswith("/"):
        url = BASE + url
    for attempt in range(3):
        try:
            r = _S.request(method, url, params={"lean": 1, **(params or {})}, json=body if raw is None else None,
                           data=raw, headers=headers or {}, verify=False, timeout=timeout)
        except (requests.ConnectionError, requests.Timeout):
            if method != "GET" or attempt == 2:
                raise
            continue
        if r.status_code >= 300:
            raise MxError(*_err(r))
        return r
    raise MxError(502, "no response from Maximo")


def get(url, **params):
    return call("GET", url, params=params).json()


def query(os_name, where=None, select="href", page=100, order=None, **extra):
    p = {"oslc.select": select, "oslc.pageSize": page}
    if where:
        p["oslc.where"] = where
    if order:
        p["oslc.orderBy"] = order
    p.update(extra)
    return get(f"/api/os/{os_name}", **p).get("member", [])


def one(os_name, where, select="href"):
    r = query(os_name, where, select, page=1)
    return r[0] if r else None


def count(os_name, where):
    return get(f"/api/os/{os_name}", **{"oslc.where": where, "count": 1}).get("totalCount", 0)


def href(os_name, where):
    r = one(os_name, where, "href")
    if not r:
        raise MxError(404, f"{os_name} not found: {where}")
    return fix(r["href"])


def create(os_name, body, props="href"):
    r = call("POST", f"/api/os/{os_name}", body=body, headers={"properties": props})
    return fix(r.headers.get("Location")), (r.json() if r.text.strip() else {})


def patch(url, body, props="href"):
    return call("POST", url, body=body, headers={"x-method-override": "PATCH", "patchtype": "MERGE", "properties": props})


def change_status(url, status, memo):
    return call("POST", url, params={"action": "wsmethod:changeStatus"}, body={"status": status, "memo": memo[:50]},
                headers={"x-method-override": "PATCH", "properties": "status"})


def script(name, **params):
    return call("GET", f"/api/script/{name}", params=params).json()


def upload(owner_href, filename, content, mime, description):
    return call("POST", owner_href + "/doclinks", raw=content, headers={
        "x-document-meta": "FILE/Attachments", "slug": filename, "x-document-description": description[:100],
        "Content-Type": mime})


def download(url):
    r = call("GET", url, headers={"Accept": "*/*"})
    return r.content, r.headers.get("content-type", "application/octet-stream")
