"""Phase 1 - Test de couverture : que voit Global Fishing Watch dans les eaux du Gabon ?

Interroge l'API Events de GFW (escales, coupures AIS, rencontres, stationnements)
sur une zone qui couvre les eaux gabonaises, sauvegarde les données brutes dans data/gfw/
et affiche un bilan. Source des données : Global Fishing Watch (globalfishingwatch.org).

Usage : python scripts/gfw_coverage_test.py [--days 365]
Le jeton est lu dans la variable d'environnement GFW_TOKEN (jamais dans le code).
"""
import argparse
import collections
import datetime as dt
import json
import os
import pathlib
import sys
import time
import urllib.error
import urllib.request

API = "https://gateway.api.globalfishingwatch.org/v3/events"

# Zone d'étude : eaux gabonaises (approximation rectangulaire de la ZEE, longitude/latitude).
# Elle déborde un peu sur Sao Tomé-et-Principe et la Guinée équatoriale : on le note dans le bilan.
LON_MIN, LON_MAX, LAT_MIN, LAT_MAX = 5.5, 11.9, -4.2, 2.4
ZONE = {
    "type": "Polygon",
    "coordinates": [[[LON_MIN, LAT_MIN], [LON_MAX, LAT_MIN], [LON_MAX, LAT_MAX],
                     [LON_MIN, LAT_MAX], [LON_MIN, LAT_MIN]]],
}

DATASETS = {
    "escales": "public-global-port-visits-events:latest",
    "coupures_ais": "public-global-gaps-events:latest",
    "rencontres": "public-global-encounters-events:latest",
    "stationnements": "public-global-loitering-events:latest",
}

PAGE = 200
MAX_EVENTS = 20000  # garde-fou pour le test


def token() -> str:
    t = os.environ.get("GFW_TOKEN", "").strip().strip("'\"")
    if not t:
        sys.exit("GFW_TOKEN absent : ajoute GFW_TOKEN='...' dans azure/secrets.env")
    return t


def post(offset: int, body: dict, tok: str) -> dict:
    url = f"{API}?offset={offset}&limit={PAGE}"
    data = json.dumps(body).encode()
    for attempt in range(1, 6):
        req = urllib.request.Request(url, data=data, method="POST", headers={
            "Authorization": f"Bearer {tok}", "Content-Type": "application/json",
            "Accept": "application/json",
            # Le pare-feu (Cloudflare, erreur 1010) bloque l'agent par défaut « Python-urllib ».
            "User-Agent": "gabon-maritime-intelligence/0.1 (student project; python)"})
        try:
            with urllib.request.urlopen(req, timeout=120) as r:
                return json.load(r)
        except urllib.error.HTTPError as e:
            detail = e.read().decode(errors="replace")[:300]
            if e.code in (429, 500, 502, 503, 504) and attempt < 5:
                wait = 10 * attempt
                print(f"  ! HTTP {e.code} (essai {attempt}/5), nouvel essai dans {wait} s...", flush=True)
                time.sleep(wait)
                continue
            if e.code == 401:
                sys.exit("HTTP 401 : jeton refusé. Vérifie GFW_TOKEN dans azure/secrets.env.")
            sys.exit(f"HTTP {e.code} : {detail}")
        except urllib.error.URLError as e:
            if attempt < 5:
                time.sleep(10 * attempt)
                continue
            sys.exit(f"Erreur réseau : {e}")


def fetch(name: str, dataset: str, start: str, end: str, tok: str) -> list:
    body = {"datasets": [dataset], "startDate": start, "endDate": end, "geometry": ZONE}
    entries, offset = [], 0
    while True:
        page = post(offset, body, tok)
        entries += page.get("entries", [])
        total = page.get("total")
        print(f"  {name} : {len(entries)} / {total if total is not None else '?'} événements", flush=True)
        nxt = page.get("nextOffset")
        if not nxt or nxt <= offset or len(entries) >= MAX_EVENTS:
            return entries
        offset = nxt


def port_name(e: dict):
    pv = e.get("port_visit") or e.get("portVisit") or {}
    for key in ("intermediateAnchorage", "startAnchorage", "endAnchorage"):
        a = pv.get(key) or {}
        if a.get("name") or a.get("topDestination"):
            return (a.get("name") or a.get("topDestination")), a.get("flag")
    return None, None


def summary(name: str, ev: list) -> None:
    print(f"\n=== {name.upper()} : {len(ev)} événements ===")
    if not ev:
        return
    vessels = {(e.get("vessel") or {}).get("id") for e in ev}
    print(f"Navires distincts : {len(vessels)}")
    months = collections.Counter((e.get("start") or "")[:7] for e in ev)
    print("Par mois :", ", ".join(f"{m}={n}" for m, n in sorted(months.items())))
    types = collections.Counter((e.get("vessel") or {}).get("type") or "inconnu" for e in ev)
    print("Types de navires :", ", ".join(f"{t}={n}" for t, n in types.most_common(8)))
    flags = collections.Counter((e.get("vessel") or {}).get("flag") or "?" for e in ev)
    print("Pavillons (top 10) :", ", ".join(f"{f}={n}" for f, n in flags.most_common(10)))
    if name == "escales":
        ports = collections.Counter()
        for e in ev:
            p, f = port_name(e)
            ports[f"{p} ({f})" if p else "port non nommé"] += 1
        print("Escales par port (top 15) :")
        for p, n in ports.most_common(15):
            print(f"   {n:6d}  {p}")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--days", type=int, default=365)
    args = ap.parse_args()
    tok = token()
    # Les données GFW ont environ 72 h de retard : on s'arrête 4 jours avant aujourd'hui.
    end = dt.date.today() - dt.timedelta(days=4)
    start = end - dt.timedelta(days=args.days)
    out = pathlib.Path("data/gfw")
    out.mkdir(parents=True, exist_ok=True)
    print(f"Zone : lon {LON_MIN}..{LON_MAX}, lat {LAT_MIN}..{LAT_MAX} | période {start} -> {end}")
    results = {}
    for name, ds in DATASETS.items():
        print(f"\n--- {name} ({ds}) ---", flush=True)
        ev = fetch(name, ds, start.isoformat(), end.isoformat(), tok)
        (out / f"{name}.json").write_text(json.dumps(ev, ensure_ascii=False))
        results[name] = ev
    for name, ev in results.items():
        summary(name, ev)
    print("\nDonnées brutes sauvegardées dans data/gfw/ (ignoré par git).")
    print("Note : la zone rectangulaire inclut une partie des eaux de Sao Tomé et de la Guinée équatoriale.")
    print("Source : Global Fishing Watch, données AIS, événements « apparents » (estimations algorithmiques).")


if __name__ == "__main__":
    main()
