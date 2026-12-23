"""
Ingestion Global Fishing Watch (API Events v3) -> data/gfw_events.csv

Quatre types d'événements AIS, sur une fenêtre glissante (365 jours par défaut) :
  port_visit (escales), gap (coupures AIS), encounter (rencontres en mer), loitering (stationnements).

Principe ELT : on garde l'événement JSON COMPLET (colonne payload) dans la couche raw ;
c'est dbt qui l'analyse ensuite (filtre ZEE du Gabon, ports, anomalies).

Zone interrogée : rectangle qui englobe la ZEE gabonaise (le filtre exact se fait dans dbt
grâce au code de ZEE 8476 fourni par GFW pour chaque événement).

Variable d'environnement : GFW_TOKEN (jeton personnel, jamais dans le code).
Source : Global Fishing Watch, globalfishingwatch.org (usage non commercial, attribution obligatoire).
"""
import argparse
import csv
import datetime as dt
import json
import os
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

API = "https://gateway.api.globalfishingwatch.org/v3/events"
LON_MIN, LON_MAX, LAT_MIN, LAT_MAX = 5.5, 11.9, -4.2, 2.4
ZONE = {"type": "Polygon", "coordinates": [[[LON_MIN, LAT_MIN], [LON_MAX, LAT_MIN],
         [LON_MAX, LAT_MAX], [LON_MIN, LAT_MAX], [LON_MIN, LAT_MIN]]]}
DATASETS = [
    "public-global-port-visits-events:latest",
    "public-global-gaps-events:latest",
    "public-global-encounters-events:latest",
    "public-global-loitering-events:latest",
    "public-global-fishing-events:latest",      # pêche apparente (navires de pêche AIS)
]
PAGE = 200
OUT = Path("data/gfw_events.csv")
OUT_SAR = Path("data/gfw_sar.csv")
REPORT = "https://gateway.api.globalfishingwatch.org/v3/4wings/report"
HEADERS_UA = "gabon-maritime-intelligence/0.1 (student project; python)"


def token() -> str:
    t = os.environ.get("GFW_TOKEN", "").strip().strip("'\"")
    if not t:
        sys.exit("GFW_TOKEN absent (azure/secrets.env)")
    return t


def post(offset: int, body: dict, tok: str) -> dict:
    url = f"{API}?offset={offset}&limit={PAGE}"
    data = json.dumps(body).encode()
    for attempt in range(1, 7):
        req = urllib.request.Request(url, data=data, method="POST", headers={
            "Authorization": f"Bearer {tok}",
            "Content-Type": "application/json",
            "Accept": "application/json",
            # Cloudflare (erreur 1010) bloque l'agent par défaut « Python-urllib »
            "User-Agent": "gabon-maritime-intelligence/0.1 (student project; python)",
        })
        try:
            with urllib.request.urlopen(req, timeout=120) as r:
                return json.load(r)
        except urllib.error.HTTPError as e:
            if e.code == 401:
                sys.exit("HTTP 401 : jeton GFW refusé")
            if e.code in (429, 500, 502, 503, 504) and attempt < 6:
                wait = min(15 * attempt, 90)
                print(f"  ! HTTP {e.code} (essai {attempt}/6), nouvel essai dans {wait} s", flush=True)
                time.sleep(wait)
                continue
            sys.exit(f"HTTP {e.code} : {e.read().decode(errors='replace')[:300]}")
        except urllib.error.URLError as e:
            if attempt < 6:
                time.sleep(15 * attempt)
                continue
            sys.exit(f"Erreur réseau : {e}")


def fetch(dataset: str, start: str, end: str, tok: str) -> list:
    body = {"datasets": [dataset], "startDate": start, "endDate": end, "geometry": ZONE}
    entries, offset = [], 0
    while True:
        page = post(offset, body, tok)
        entries += page.get("entries", [])
        nxt = page.get("nextOffset")
        if not nxt or nxt <= offset:
            break
        offset = nxt
    print(f"  {dataset} : {len(entries)} événements (total annoncé : {page.get('total')})", flush=True)
    return entries


def sar_report(matched: bool, start: str, end: str, tok: str) -> list:
    """Détections radar Sentinel-1 (4Wings, public-global-sar-presence), par jour et cellule de 0,01°.
    Zone : ZEE officielle du Gabon (région GFW public-eez-areas 8476) ; repli sur le rectangle si refusée."""
    params = {"spatial-resolution": "HIGH", "temporal-resolution": "DAILY", "group-by": "FLAG",
              "datasets[0]": "public-global-sar-presence:latest", "date-range": f"{start},{end}",
              "format": "JSON", "filters[0]": f"matched='{str(matched).lower()}'"}
    tries = [("ZEE du Gabon", "GET", {**params, "region-id": "8476", "region-dataset": "public-eez-areas"}, None),
             ("rectangle", "POST", params, {"geojson": {"type": "FeatureCollection", "features": [
                 {"type": "Feature", "properties": {}, "geometry": ZONE}]}})]
    for name, method, prm, body in tries:
        url = REPORT + "?" + urllib.parse.urlencode(prm)
        for attempt in range(1, 7):
            req = urllib.request.Request(url, data=json.dumps(body).encode() if body else None, method=method,
                                         headers={"Authorization": f"Bearer {tok}", "Content-Type": "application/json",
                                                  "Accept": "application/json", "User-Agent": HEADERS_UA})
            try:
                with urllib.request.urlopen(req, timeout=180) as r:
                    data = json.load(r)
                rows = [x for e in data.get("entries", []) for v in e.values() for x in v]
                print(f"  radar {'avec' if matched else 'sans'} AIS ({name}) : {len(rows)} lignes", flush=True)
                return [dict(x, matched=matched, zone_requete=name) for x in rows]
            except urllib.error.HTTPError as e:
                msg = e.read().decode(errors="replace")[:200]
                if e.code in (429, 500, 502, 503, 504, 524) and attempt < 6:
                    print(f"  ! radar HTTP {e.code} (essai {attempt}/6), nouvel essai dans {20 * attempt} s", flush=True)
                    time.sleep(20 * attempt)
                    continue
                print(f"  ! radar ({name}) refusé : HTTP {e.code} {msg}", flush=True)
                break
    sys.exit("Rapport radar impossible")


def ingest_sar(start: str, end: str, tok: str) -> None:
    rows = sar_report(False, start, end, tok)
    time.sleep(5)                                   # un seul rapport à la fois par jeton
    rows += sar_report(True, start, end, tok)
    extracted = dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")
    with OUT_SAR.open("w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["date", "lat", "lon", "detections", "matched", "flag", "vessel_ids", "zone_requete", "extracted_at"])
        for r in rows:
            w.writerow([r.get("date"), r.get("lat"), r.get("lon"), r.get("detections"), r["matched"],
                        r.get("flag") or "", r.get("vesselIDs"), r["zone_requete"], extracted])
    print(f"{OUT_SAR} : {len(rows)} détections radar écrites", flush=True)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--days", type=int, default=365)
    args = ap.parse_args()
    tok = token()
    end = dt.date.today() - dt.timedelta(days=3)       # les données GFW ont ~72 h de retard
    start = end - dt.timedelta(days=args.days)
    print(f"GFW : période {start} -> {end}", flush=True)

    rows, seen = [], set()
    for ds in DATASETS:
        for e in fetch(ds, start.isoformat(), end.isoformat(), tok):
            if e["id"] in seen:
                continue
            seen.add(e["id"])
            rows.append([e["id"], e.get("type"), e.get("start"), e.get("end"),
                         json.dumps(e, ensure_ascii=False, separators=(",", ":"))])

    if not rows:
        sys.exit("Aucun événement reçu : source vide ou indisponible")
    OUT.parent.mkdir(exist_ok=True)
    extracted = dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")
    with OUT.open("w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["event_id", "event_type", "start_ts", "end_ts", "payload", "extracted_at"])
        for r in rows:
            w.writerow(r + [extracted])
    print(f"{OUT} : {len(rows)} événements écrits", flush=True)

    # Radar : données publiées avec ~5 jours de retard
    sar_end = dt.date.today() - dt.timedelta(days=5)
    ingest_sar((sar_end - dt.timedelta(days=args.days)).isoformat(), sar_end.isoformat(), tok)


if __name__ == "__main__":
    main()
