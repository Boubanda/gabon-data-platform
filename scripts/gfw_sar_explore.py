"""
Exploration : que voit le RADAR satellite (Sentinel-1) au large du Gabon ?
Détections de navires de Global Fishing Watch (4Wings, public-global-sar-presence), séparées en :
  matched=true  -> détection associée à un signal AIS (navire identifié)
  matched=false -> aucun AIS correspondant (navire « fantôme » ou trop petit pour avoir l'AIS)
Sauvegarde les réponses brutes dans data/gfw/ et affiche un bilan. Source : © Global Fishing Watch.
Usage : python scripts/gfw_sar_explore.py [--days 365]
"""
import argparse
import collections
import datetime as dt
import io
import json
import os
import pathlib
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import zipfile

URL = "https://gateway.api.globalfishingwatch.org/v3/4wings/report"
LON_MIN, LON_MAX, LAT_MIN, LAT_MAX = 5.5, 11.9, -4.2, 2.4
POLY = {"type": "FeatureCollection", "features": [{"type": "Feature", "properties": {}, "geometry": {
    "type": "Polygon", "coordinates": [[[LON_MIN, LAT_MIN], [LON_MAX, LAT_MIN], [LON_MAX, LAT_MAX],
                                        [LON_MIN, LAT_MAX], [LON_MIN, LAT_MIN]]]}}]}


def token():
    t = os.environ.get("GFW_TOKEN", "").strip().strip("'\"")
    return t or sys.exit("GFW_TOKEN absent")


def report(matched, start, end, tok):
    params = {
        "spatial-resolution": "HIGH", "temporal-resolution": "DAILY", "group-by": "FLAG",
        "datasets[0]": "public-global-sar-presence:latest", "date-range": f"{start},{end}",
        "format": "JSON", "filters[0]": f"matched='{str(matched).lower()}'",
    }
    url = URL + "?" + urllib.parse.urlencode(params)
    # La documentation est ambiguë sur la forme du polygone : on essaie les variantes courantes
    # et on garde la première acceptée par l'API (une erreur 422 « body malformed » fait passer à la suivante).
    feature = POLY["features"][0]
    variants = [("FeatureCollection", {"geojson": POLY}), ("Feature", {"geojson": feature}),
                ("Geometry", {"geojson": feature["geometry"]}), ("FeatureCollection en texte", {"geojson": json.dumps(POLY)}),
                ("region", {"region": {"geojson": POLY}})]
    raw = ctype = None
    for name, payload in variants:
        body = json.dumps(payload).encode()
        for attempt in range(1, 7):
            req = urllib.request.Request(url, data=body, method="POST", headers={
                "Authorization": f"Bearer {tok}", "Content-Type": "application/json",
                "User-Agent": "gabon-maritime-intelligence/0.1 (student project; python)"})
            try:
                with urllib.request.urlopen(req, timeout=180) as r:
                    raw = r.read()
                    ctype = r.headers.get("Content-Type", "")
                print(f"  forme du polygone acceptée : {name}", flush=True)
                break
            except urllib.error.HTTPError as e:
                msg = e.read().decode(errors="replace")[:400]
                if e.code == 422 and "body" in msg:
                    print(f"  forme « {name} » refusée (422), essai de la suivante", flush=True)
                    break
                if e.code in (429, 500, 502, 503, 504, 524) and attempt < 6:
                    print(f"  ! HTTP {e.code} (essai {attempt}/6) : {msg[:150]} -> nouvel essai dans {20 * attempt} s", flush=True)
                    time.sleep(20 * attempt)
                    continue
                sys.exit(f"HTTP {e.code} : {msg}")
        if raw is not None:
            break
    if raw is None:
        sys.exit("Aucune forme de polygone acceptée par l'API")
    print(f"  réponse : {len(raw)} octets, type {ctype}", flush=True)
    if raw[:2] == b"PK":                          # archive zip (données + avertissements de GFW)
        z = zipfile.ZipFile(io.BytesIO(raw))
        print("  fichiers dans l'archive :", z.namelist())
        data = None
        for n in z.namelist():
            if n.endswith(".json"):
                data = json.loads(z.read(n))
        return data
    return json.loads(raw)


def entries_of(data):
    if isinstance(data, dict) and "entries" in data:
        out = []
        for e in data["entries"]:
            out += next(iter(e.values())) if isinstance(e, dict) and len(e) == 1 and isinstance(next(iter(e.values())), list) else [e]
        return out
    if isinstance(data, list):
        return data
    return []


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--days", type=int, default=365)
    args = ap.parse_args()
    tok = token()
    end = dt.date.today() - dt.timedelta(days=5)
    start = end - dt.timedelta(days=args.days)
    out = pathlib.Path("data/gfw")
    out.mkdir(parents=True, exist_ok=True)
    print(f"Radar Sentinel-1, zone du Gabon, {start} -> {end}")
    for matched in (False, True):
        label = "AVEC AIS (identifiés)" if matched else "SANS AIS (fantômes)"
        print(f"\n--- Détections {label} ---", flush=True)
        data = report(matched, start.isoformat(), end.isoformat(), tok)
        (out / f"sar_matched_{str(matched).lower()}.json").write_text(json.dumps(data), encoding="utf-8")
        rows = entries_of(data)
        print(f"  lignes : {len(rows)}")
        if rows:
            print("  champs :", sorted(rows[0].keys()))
            print("  exemple :", json.dumps(rows[0], ensure_ascii=False)[:400])
            det = sum((r.get("detections") or 0) for r in rows)
            days = collections.Counter(str(r.get("date", ""))[:7] for r in rows)
            print(f"  détections totales : {det}")
            print("  par mois :", ", ".join(f"{m}={n}" for m, n in sorted(days.items())))
            if matched:
                flags = collections.Counter(r.get("flag") for r in rows)
                print("  pavillons :", flags.most_common(10))
        else:
            print("  aperçu brut :", json.dumps(data, ensure_ascii=False)[:600])
        time.sleep(5)                              # un seul rapport à la fois par jeton


if __name__ == "__main__":
    main()
