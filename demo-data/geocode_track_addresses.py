#!/usr/bin/env python3
"""Reverse-geocode the track service addresses (lat/long -> street, city, state, postcode, country, name).

  python3 demo-data/geocode_track_addresses.py [--limit N] [--push]

Source: OpenStreetMap Nominatim (https://operations.osmfoundation.org/policies/nominatim/): 1 request/s, identifying
User-Agent, results cached in data/04-network/track-address-geocode.json (key = lat,long rounded to 4 dp, ~11 m) so a
re-run is resumable and instant. Postcode falls back to postcodes.io when Nominatim has none.
Merges the fields into data/04-network/track-addresses.json (re-run this after gen_wales_track.py, which rewrites
that file); --push also PATCHes the live mxapiseraddress records (only fields that differ).

Field mapping (Maximo SERVICEADDRESS):
  Name -> description (<=50: "<nearest name or road> - <ELR> track <id>")   Street -> streetaddress + staddrstreet (+ staddrnumber)
  City -> city   State/Province -> regiondistrict ("Wales"/"England"; see below)   Zip/Postal Code -> postalcode
  Country -> country ("GB", as the existing demo addresses)   County -> county
STATEPROVINCE is validated against a domain that only holds US states / Canadian provinces (BMXAA4190E for "Wales"),
so, like the existing demo addresses (ST-ABE ...), the country nation goes in Region/District and State/Province stays empty.
"""
import argparse
import json
import ssl
import sys
import time
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

D = Path(__file__).resolve().parent / "data/04-network"
UA = "maximo-demo-loader/1.0 (demo data enrichment; contact: dancrow)"
CACHE = D / "track-address-geocode.json"
try:    # the python.org macOS build ships no CA bundle; certifi (installed with pyproj) provides one
    import certifi
    CTX = ssl.create_default_context(cafile=certifi.where())
except ImportError:
    CTX = ssl.create_default_context()


def get(url):
    for attempt in range(4):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": UA}), timeout=30, context=CTX) as r:
                return json.loads(r.read().decode())
        except Exception as e:
            if attempt == 3:
                print(f"  FAIL {url[:90]}: {e}", file=sys.stderr)
                return None
            time.sleep(5 * (attempt + 1))


def nominatim(lat, lon):
    js = get("https://nominatim.openstreetmap.org/reverse?" + urllib.parse.urlencode(
        {"format": "jsonv2", "zoom": 18, "addressdetails": 1, "accept-language": "en-GB", "lat": lat, "lon": lon}))
    if not js or "address" not in js:
        return None
    a = js["address"]
    return {"name": js.get("name") or a.get("road") or "", "road": a.get("road") or a.get("pedestrian") or a.get("path") or "",
            "house": a.get("house_number") or "",
            "city": a.get("city") or a.get("town") or a.get("village") or a.get("hamlet") or a.get("suburb") or "",
            "county": a.get("county") or a.get("state_district") or "",
            "state": (a.get("state") or "").split("/")[-1].strip(), "postcode": a.get("postcode") or "",
            "country": (a.get("country_code") or "").upper()}


def postcode(lat, lon):
    js = get(f"https://api.postcodes.io/postcodes?lon={lon}&lat={lat}&limit=1")
    return ((js or {}).get("result") or [{}])[0].get("postcode") or ""


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--limit", type=int, help="geocode at most N new points (testing)")
    ap.add_argument("--push", action="store_true", help="PATCH the live Maximo service addresses")
    a = ap.parse_args()
    addrs = json.loads((D / "track-addresses.json").read_text())
    ELR_TRK = {x["assetnum"]: x["description"].split(" (NWR")[0].replace(" track ID ", " track ").replace("Track ", "", 1)
               for x in json.loads((D / "track-assets.json").read_text())}
    ELR_TRK = {"NWR" + k: v for k, v in ELR_TRK.items()}       # "ABD track 1100"
    cache = json.loads(CACHE.read_text()) if CACHE.exists() else {}
    key = lambda r: f'{r["latitudey"]:.4f},{r["longitudex"]:.4f}'
    todo = list(dict.fromkeys(key(r) for r in addrs if key(r) not in cache))
    if a.limit:
        todo = todo[:a.limit]
    print(f"{len(addrs)} addresses, {len(cache)} cached, {len(todo)} to geocode (~{len(todo) // 55 + 1} min)", flush=True)
    for i, k in enumerate(todo, 1):
        lat, lon = k.split(",")
        g = nominatim(lat, lon)
        if g is not None:
            if not g["postcode"]:
                g["postcode"] = postcode(lat, lon)
            cache[k] = g
        if i % 25 == 0 or i == len(todo):
            CACHE.write_text(json.dumps(cache, indent=0))
            print(f"  {i}/{len(todo)}", flush=True)
        time.sleep(1.1)
    done = 0
    for r in addrs:
        g = cache.get(key(r))
        if not g:
            continue
        elr_trk = ELR_TRK[r["addresscode"]]                          # "<ELR> track <id>", from the asset list (idempotent)
        name = g["name"] or g["road"] or g["city"]
        r.update({"description": f"{name[:max(0, 47 - len(elr_trk))].rstrip()} - {elr_trk}", "streetaddress": g["road"][:130], "staddrstreet": g["road"][:50],
                  "city": g["city"][:36], "county": g["county"][:36], "regiondistrict": g["state"][:36],
                  "postalcode": g["postcode"][:12], "country": (g["country"] or "GB")[:8]})
        if g["house"]:
            r["staddrnumber"] = g["house"][:9]
        done += 1
    (D / "track-addresses.json").write_text(json.dumps(addrs, indent=1) + "\n")
    print(f"track-addresses.json: {done}/{len(addrs)} enriched")
    if a.push:
        sys.path.insert(0, str(Path(__file__).resolve().parent))
        from maximo_client import Maximo
        m = Maximo()
        fields = ("description", "streetaddress", "staddrstreet", "city", "county", "regiondistrict", "postalcode", "country", "staddrnumber")
        todo_push = [r for r in addrs if "city" in r]
        stored = {}      # read what is stored, then PATCH only the differences
        for i in range(0, len(todo_push), 50):
            vals = ",".join('"%s"' % r["addresscode"] for r in todo_push[i:i + 50])
            for x in m.get("mxapiseraddress", f"addresscode in [{vals}]", select="addresscode,href," + ",".join(fields), page=100):
                stored[x["addresscode"]] = x

        def push(r):
            x = stored.get(r["addresscode"])
            if not x:
                return "missing"
            b = {k: r[k] for k in fields if k in r and str(x.get(k, "")).upper() != str(r[k]).upper()}   # Maximo upper-cases city
            if not b:
                return "same"
            st, js, _ = m.call("POST", x["href"] + "?lean=1", b, {"x-method-override": "PATCH", "patchtype": "MERGE"})
            if st not in (200, 204):
                print(f"  FAIL {r['addresscode']} HTTP {st}: {str(js)[:200]}", file=sys.stderr)
            return st
        with ThreadPoolExecutor(6) as ex:
            res = list(ex.map(push, todo_push))
        print("push:", {str(c): res.count(c) for c in set(res)})


if __name__ == "__main__":
    main()
