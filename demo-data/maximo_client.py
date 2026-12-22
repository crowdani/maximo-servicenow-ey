"""Maximo REST client for the demo-data loader (stdlib only).

Implements the ibm-maximo-suite skill rules:
  * env scaffold of skill section 2.4 (maximo.env, gitignored)
  * /api route + apikey header + x-public-uri (MAS: SAML/OIDC)
  * lean=1 on every call, named `properties` sets (never `*`)
  * preflight: whoami + systeminfo + apimeta (section 2.3)
  * SYNC + patchtype MERGE for idempotent upserts (section 3.4)
  * BULK with per-element inspection and optional allornothing (section 3.5)
  * wsmethod:changeStatus for status changes (section 5)
  * transactionid per logical write, reused on retry; 409 = already committed
  * backoff on 5xx / network errors; BMXAA messages mapped to remediation hints
  * payload validation against the instance's own jsonschemas (--dry-run)
"""
import http.client
import json
import os
import ssl
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

HINTS = {
    "BMXAA9549E": "API key invalid/expired: create a new key and update MAXIMO_APIKEY.",
    "BMXAA9301E": "User lacks access to this object structure: grant the MXAPI* OS in Security Groups.",
    "BMXAA1496E": "Record not found for SYNC/update: it will be created instead.",
    "BMXAA4049E": "Value exceeds the attribute's maxLength: shorten it (see the jsonschema).",
    "BMXAA2528E": "Craft/skill-level combination invalid: use an existing CRAFT (and skill level) in the org.",
    "BMXAA0215E": "Unit of measure missing: load units (01-reference/units.json) first.",
    "BMXAA4494E": "Actual dates must be in the past.",
    "BMXAA4605E": "Planned materials/services can only be edited before INPRG.",
    "BMXAA4606E": "Planned labour can only be edited before INPRG.",
    "BMXAA1877E": "Storeroom/bin does not hold the item: check binnum and balances.",
    "BMXAA1339E": "A key attribute is missing in the payload for SYNC.",
    "BMXAA2903E": "Meter reading is older than the last reading: readings cannot be back-dated.",
    "BMXAA1870E": "Material issues must be written through the work order (mxapiwodetail matusetrans).",
}


def load_env(path=ROOT / "maximo.env"):
    env = dict(os.environ)
    if path.exists():
        for line in path.read_text().splitlines():
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                k, v = line.split("=", 1)
                env.setdefault(k.strip(), v.strip())
    return env


def explain(js):
    """Readable remediation for a Maximo error body (rule 9)."""
    err = (js or {}).get("Error", {}) if isinstance(js, dict) else {}
    code = err.get("reasonCode") or ""
    msg = (err.get("message") or str(js))[:260].replace("\n", " ")
    hint = HINTS.get(code)
    return f"{msg}" + (f"  -> {hint}" if hint else "")


class MaximoError(RuntimeError):
    pass


class Maximo:
    def __init__(self, dry_run=False, mock=False, verify_tls=False):
        env = load_env()
        self.mock = mock or env.get("DEMO_MODE", "live") == "mock"
        self.dry_run = dry_run or self.mock
        self.org = env.get("MAXIMO_ORG", "NWRAIL")
        self.site = env.get("MAXIMO_SITE", "WALES")
        base = env.get("MAXIMO_BASE_URL", "").rstrip("/")
        route = env.get("MAXIMO_ROUTE", "/api")
        self.root = base + route                      # .../maximo/api
        self.os = self.root + "/os"
        self.public = env.get("MAXIMO_PUBLIC_URI", self.root)
        self.key = env.get("MAXIMO_APIKEY", "")
        if env.get("MAXIMO_AUTH", "apikey") != "apikey":
            raise MaximoError("Only MAXIMO_AUTH=apikey is implemented (MAS/SAML/OIDC route).")
        self.ctx = ssl.create_default_context()
        if not verify_tls:                            # TechZone uses a private CA
            self.ctx.check_hostname = False
            self.ctx.verify_mode = ssl.CERT_NONE
        self._schemas = {}
        self._apimeta = None
        self.offline = False          # set by load.py when mock mode has no reachable instance

    # ------------------------------------------------------------------ http
    def call(self, method, url, body=None, headers=None, retries=3, timeout=120):
        h = {"apikey": self.key, "Accept": "application/json", "x-public-uri": self.public}
        if body is not None:
            h["Content-Type"] = "application/json"
        h.update(headers or {})
        h = {k: v for k, v in h.items() if v is not None}   # a None value drops a default header
        data = json.dumps(body).encode() if body is not None else None
        for attempt in range(retries + 1):
            req = urllib.request.Request(url, data=data, headers=h, method=method)
            try:
                with urllib.request.urlopen(req, context=self.ctx, timeout=timeout) as r:
                    txt = r.read().decode()
                    return r.status, (json.loads(txt) if txt.strip() else {}), dict(r.headers)
            except urllib.error.HTTPError as e:
                txt = e.read().decode()
                try:
                    js = json.loads(txt)
                except ValueError:
                    js = {"raw": txt}
                if e.code >= 500 and attempt < retries:      # 5xx: back off, same transactionid
                    time.sleep(2 ** attempt)
                    continue
                return e.code, js, dict(e.headers)
            except (urllib.error.URLError, TimeoutError, ConnectionError, http.client.IncompleteRead):
                if attempt >= retries:
                    raise
                time.sleep(2 ** attempt)

    @staticmethod
    def _txn():
        return uuid.uuid4().hex

    def _q(self, os_name, **q):
        q = {"lean": 1, **q}
        return f"{self.os}/{os_name}?{urllib.parse.urlencode(q)}"

    # ------------------------------------------------------------- preflight
    def preflight(self, needed_os):
        """whoami + systeminfo + apimeta (skill 2.3). Returns True when ready."""
        ok = True
        for p in ("whoami", "systeminfo"):
            st, js, _ = self.call("GET", f"{self.root}/{p}?lean=1")
            if st != 200:
                print(f"  preflight {p}: HTTP {st} {explain(js)}", file=sys.stderr)
                return False
            if p == "whoami":
                print(f"  whoami: {js.get('userName') or js.get('spi:userName')} "
                      f"(default site {js.get('defaultSite')})")
            else:
                print(f"  systeminfo: {js.get('appServer')} / {js.get('database', {}).get('dbProductName')}")
        st, js, _ = self.call("GET", f"{self.root}/apimeta?lean=1", headers={"x-public-uri": None})  # public-uri rewriting truncates this large body
        if st != 200:
            print(f"  preflight apimeta: HTTP {st} {explain(js)}", file=sys.stderr)
            return False
        self._apimeta = {x["osName"].lower() for x in js}
        for o in sorted(needed_os):
            if o not in self._apimeta:
                print(f"  MISSING object structure {o.upper()} in apimeta", file=sys.stderr)
                ok = False
        print(f"  apimeta: {len(self._apimeta)} object structures; all {len(needed_os)} required present"
              if ok else "  apimeta: required object structures missing")
        return ok

    # ----------------------------------------------------------------- query
    def get(self, os_name, where=None, select="href", page=100, **extra):
        if self.offline:
            return []
        q = {"oslc.pageSize": page, "oslc.select": select}
        if where:
            q["oslc.where"] = where
        q.update(extra)
        st, js, _ = self.call("GET", self._q(os_name, **q))
        if st != 200:
            raise MaximoError(f"GET {os_name} {st}: {explain(js)}")
        return js.get("member", [])

    def count(self, os_name, where):
        """count=1 without oslc.select is the cheapest count (skill section 4)."""
        if self.offline:
            return 0
        q = {"count": 1}
        if where:
            q["oslc.where"] = where
        st, js, _ = self.call("GET", self._q(os_name, **q))
        if st != 200:
            raise MaximoError(f"COUNT {os_name} {st}: {explain(js)}")
        return js.get("totalCount", 0)

    def one(self, os_name, where, select="href"):
        r = self.get(os_name, where, select=select, page=1)
        return r[0] if r else None

    # ---------------------------------------------------------------- schema
    def schema(self, os_name):
        if os_name not in self._schemas:
            st, js, _ = self.call("GET", f"{self.root}/jsonschemas/{os_name}")
            self._schemas[os_name] = js if st == 200 else None
        return self._schemas[os_name]

    def _sub(self, ref):
        if ref not in self._schemas:
            st, js, _ = self.call("GET", ref.replace("http://localhost", self.root.split("/maximo")[0]))
            self._schemas[ref] = js if st == 200 else None
        return self._schemas[ref]

    def validate(self, os_name, record, path=""):
        """Check a payload against the instance's jsonschema. Returns a list of problems."""
        if self.offline:
            return []
        sc = self.schema(os_name)
        if not sc:
            return [f"{os_name}: no jsonschema available"]
        return self._validate(sc, record, os_name, path or os_name)

    def _validate(self, sc, rec, os_name, path):
        problems = []
        props = sc.get("properties", {})
        for k, v in rec.items():
            if k.startswith("_"):
                continue
            if k not in props:
                problems.append(f"{path}.{k}: unknown attribute")
                continue
            p = props[k]
            if p.get("type") == "string" and isinstance(v, str) and p.get("maxLength") and len(v) > p["maxLength"]:
                problems.append(f"{path}.{k}: length {len(v)} > maxLength {p['maxLength']}")
            if p.get("type") == "array" and isinstance(v, list):
                ref = p.get("items", {}).get("definition", {}).get("subSchema", {}).get("$ref")
                if ref:
                    sub = self._sub(ref)
                    if sub:
                        for i, row in enumerate(v):
                            problems += self._validate(sub, row, os_name, f"{path}.{k}[{i}]")
        return problems

    # ---------------------------------------------------------------- writes
    def sync(self, os_name, record, key, props, create_only=False):
        """Idempotent upsert via SYNC + MERGE (skill 3.4).

        This instance answers SYNC for a *new* record with BMXAA1496E, so only
        that specific error falls back to a plain POST create.
        create_only skips records that already exist (inventory balances, job plan).
        """
        where = " and ".join(f'{k}="{record[k]}"' for k in key)
        if self.dry_run:
            print(f"  [dry-run] SYNC {os_name} [{where}] {json.dumps(record)[:110]}")
            return True
        if create_only and self.count(os_name, where):
            return True
        hdrs = {"properties": props, "transactionid": self._txn()}
        st, js, _ = self.call("POST", self._q(os_name), record,
                              {**hdrs, "x-method-override": "SYNC", "patchtype": "MERGE"})
        if st == 400 and (js.get("Error", {}).get("reasonCode") == "BMXAA1496E"):
            st, js, _ = self.call("POST", self._q(os_name), record, {**hdrs, "transactionid": self._txn()})
        return self._result(os_name, where, st, js)

    def patch(self, os_name, where, body, props, only_changed=False):
        """PATCH (MERGE) an existing record located by oslc.where.

        only_changed sends just the scalar fields that differ from the stored values, so
        a re-run never touches attributes Maximo has since made read-only (e.g. jpnum).
        """
        if self.dry_run:
            print(f"  [dry-run] PATCH {os_name} [{where}] {json.dumps(body)[:110]}")
            return True
        rec = self.one(os_name, where, select="href," + ",".join(body) if only_changed else "href")
        if not rec:
            print(f"  FAIL {os_name} [{where}]: record not found", file=sys.stderr)
            return False
        if only_changed:
            body = {k: v for k, v in body.items() if str(rec.get(k)) != str(v)}
            if not body:
                return True
        st, js, _ = self.call("POST", rec["href"] + "?lean=1", body,
                              {"x-method-override": "PATCH", "patchtype": "MERGE",
                               "properties": props, "transactionid": self._txn()})
        return self._result(os_name, where, st, js)

    def _missing(self, os_name, records, key):
        """Records not yet present. One `in [...]` query per chunk instead of one count per record.
        The first key attribute is queried; any other key attributes are constant per batch."""
        k0 = key[0]
        have = set()
        for i in range(0, len(records), 50):
            vals = ",".join('"%s"' % r[k0] for r in records[i:i + 50])
            have |= {str(x[k0]) for x in self.get(os_name, f"{k0} in [{vals}]", select=k0, page=100)}
        return [r for r in records if str(r[k0]) not in have]

    def bulk_add(self, os_name, records, key, props, allornothing=False, chunk=100):
        """BULK Add of records not yet present; every response element is inspected."""
        todo = list(records) if self.dry_run else self._missing(os_name, records, key)
        if not todo:
            return True
        if self.dry_run:
            print(f"  [dry-run] BULK Add {os_name}: {len(todo)} record(s)")
            return True
        ok = True
        for i in range(0, len(todo), chunk):
            part = todo[i:i + chunk]
            hdrs = {"x-method-override": "BULK", "properties": props, "transactionid": self._txn()}
            if allornothing:
                hdrs["allornothing"] = "1"
            st, js, _ = self.call("POST", self._q(os_name), [{"_data": r, "_action": "Add"} for r in part], hdrs)
            if st != 200 or not isinstance(js, list):
                print(f"  FAIL BULK {os_name} HTTP {st}: {explain(js)}", file=sys.stderr)
                ok = False
                continue
            for r, el in zip(part, js):               # 200 overall does not mean success
                s = str(el.get("_responsemeta", {}).get("status", ""))
                if not s.startswith("2"):
                    ok = False
                    print(f"  FAIL BULK {os_name} {[r[k] for k in key]}: "
                          f"{explain(el.get('_responsedata', el))}", file=sys.stderr)
        return ok

    def attach(self, os_name, where, filename, content, mime, description):
        """Create a doclink (skill: actions-attachments-workflow.md). Raw body, no multipart;
        skipped when a doclink with the same file name already exists (no update, only delete+recreate)."""
        rec = self.one(os_name, where)
        if not rec:
            print(f"  FAIL attach [{where}]: record not found", file=sys.stderr)
            return False
        st, js, _ = self.call("GET", rec["href"] + "/doclinks?lean=1")
        if any((d.get("describedBy", {}) or {}).get("fileName") == filename for d in js.get("member", [])):
            return True
        if self.dry_run:
            print(f"  [dry-run] ATTACH {filename} ({len(content)} bytes) -> {where}")
            return True
        req = urllib.request.Request(rec["href"] + "/doclinks?lean=1", data=content, method="POST", headers={
            "apikey": self.key, "x-public-uri": self.public, "x-document-meta": "FILE/Attachments",
            "slug": filename, "x-document-description": description, "Content-Type": mime,
            "transactionid": self._txn()})
        try:
            with urllib.request.urlopen(req, context=self.ctx, timeout=timeout) as r:
                return r.status in (200, 201)
        except urllib.error.HTTPError as e:
            print(f"  FAIL attach {filename} HTTP {e.code}: {e.read().decode()[:200]}", file=sys.stderr)
            return False

    def change_status(self, os_name, where, status, memo="demo loader"):
        """Status change through the changeStatus service method (skill section 5)."""
        if self.dry_run:
            print(f"  [dry-run] ACTION changeStatus {os_name} [{where}] -> {status}")
            return True
        rec = self.one(os_name, where)
        if not rec:
            print(f"  FAIL changeStatus [{where}]: not found", file=sys.stderr)
            return False
        st, js, _ = self.call("POST", rec["href"] + "?lean=1&action=wsmethod:changeStatus",
                              {"status": status, "memo": memo},
                              {"x-method-override": "PATCH", "properties": "wonum,status",
                               "transactionid": self._txn()})
        return self._result(os_name, f"{where} -> {status}", st, js)

    def _result(self, os_name, what, st, js):
        if st in (200, 201, 204, 409):             # 409 = transactionid replay: already committed
            return True
        print(f"  FAIL {os_name} [{what}] HTTP {st}: {explain(js)}", file=sys.stderr)
        return False
