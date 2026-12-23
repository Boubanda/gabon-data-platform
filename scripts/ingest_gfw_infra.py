"""Plateformes et structures offshore fixes dans la ZEE du Gabon (Global Fishing Watch).

Source : jeu « public-fixed-infrastructure-data:latest » (Paolo et al., détections Sentinel-1 / Sentinel-2,
classées oil / wind / unknown par apprentissage profond), via l'API Bulk Download (asynchrone) :
  1. POST /v3/bulk-reports          -> crée le rapport (ZEE du Gabon, JSON)
  2. GET  /v3/bulk-reports/{id}     -> attend le statut « done »
  3. GET  /v3/bulk-reports/{id}/query -> lit les détections page par page
Les détections (une par passage satellite) sont regroupées par structure (structure_id).

Sortie : data/gfw_infra.csv (une ligne par structure). Les infrastructures bougent peu : si le fichier a
moins de 7 jours, le script ne refait pas d'appel (option --force pour forcer).
Variable d'environnement : GFW_TOKEN.
"""
import argparse
import csv
import datetime as dt
import json
import os
import statistics
import sys
import time
import urllib.error
import urllib.request
from collections import defaultdict
from pathlib import Path

BASE = "https://gateway.api.globalfishingwatch.org/v3/bulk-reports"
DATASET = "public-fixed-infrastructure-data:latest"
EEZ_GABON = 8476
OUT = Path("data/gfw_infra.csv")
UA = "gabon-maritime-intelligence/0.1 (student project; python)"
# Rectangle de secours si la région ZEE est refusée (même zone que ingest_gfw.py)
RECT = {"type": "FeatureCollection", "features": [{"type": "Feature", "properties": {}, "geometry": {
    "type": "Polygon", "coordinates": [[[7.5, -4.5], [11.5, -4.5], [11.5, 2.5], [7.5, 2.5], [7.5, -4.5]]]}}]}


def token() -> str:
    t = os.environ.get("GFW_TOKEN", "").strip().strip("'\"")
    if not t:
        sys.exit("GFW_TOKEN absent (azure/secrets.env)")
    return t


def call(method: str, url: str, tok: str, body: dict | None = None) -> dict:
    data = json.dumps(body).encode() if body is not None else None
    for essai in range(5):
        req = urllib.request.Request(url, data=data, method=method, headers={
            "Authorization": f"Bearer {tok}", "Content-Type": "application/json",
            "Accept": "application/json", "User-Agent": UA})
        try:
            with urllib.request.urlopen(req, timeout=120) as r:
                return json.loads(r.read() or b"{}")
        except urllib.error.HTTPError as e:
            msg = e.read().decode(errors="replace")[:600]
            if e.code in (429, 500, 502, 503, 504) and essai < 4:
                time.sleep(10 * (essai + 1))
                continue
            raise RuntimeError(f"HTTP {e.code} sur {method} {url} : {msg}") from None
    raise RuntimeError("abandon après 5 essais")


def creer_rapport(tok: str) -> tuple[str, str]:
    nom = f"gabon-infra-{dt.date.today():%Y%m%d}-{int(time.time())}"
    variantes = [
        ("ZEE du Gabon", {"region": {"dataset": "public-eez-areas", "id": EEZ_GABON}}),
        ("rectangle", {"geojson": RECT}),
        ("rectangle (texte)", {"geojson": json.dumps(RECT)}),
    ]
    erreurs = []
    for libelle, zone in variantes:
        for filtres in ([], ["label = 'oil'"]):
            body = {"name": nom, "dataset": DATASET, "format": "JSON", "filters": filtres, **zone}
            try:
                r = call("POST", BASE, tok, body)
                print(f"Rapport créé ({libelle}, filtres={filtres or 'aucun'}) : id={r.get('id')} statut={r.get('status')}")
                return r["id"], libelle
            except RuntimeError as e:
                erreurs.append(f"- {libelle}, filtres={filtres}: {e}")
    sys.exit("Aucune variante acceptée :\n" + "\n".join(erreurs))


def attendre(rid: str, tok: str, max_s: int = 900) -> None:
    t0 = time.time()
    while time.time() - t0 < max_s:
        r = call("GET", f"{BASE}/{rid}", tok)
        st = r.get("status")
        print(f"  statut : {st} ({int(time.time() - t0)} s)")
        if st == "done":
            return
        if st == "failed":
            sys.exit(f"Le rapport a échoué : {json.dumps(r)[:600]}")
        time.sleep(15)
    sys.exit("Délai dépassé en attendant le rapport")


def lire(rid: str, tok: str) -> list:
    rows, offset = [], 0
    while True:
        r = call("GET", f"{BASE}/{rid}/query?limit=1000&offset={offset}", tok)
        page = r.get("entries") or []
        rows += page
        print(f"  {len(rows)} / {r.get('total', '?')} détections lues")
        nxt = r.get("nextOffset")
        if not page or nxt in (None, offset):
            return rows
        offset = nxt


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--force", action="store_true", help="refaire l'appel même si le fichier est récent")
    args = ap.parse_args()
    if OUT.exists() and not args.force and time.time() - OUT.stat().st_mtime < 7 * 86400:
        print(f"{OUT} a moins de 7 jours : pas de nouvel appel (--force pour forcer).")
        return
    tok = token()
    rid, zone = creer_rapport(tok)
    attendre(rid, tok)
    det = lire(rid, tok)
    if det:
        print("Exemple de détection :", json.dumps(det[0], ensure_ascii=False)[:500])
    par = defaultdict(list)
    for d in det:
        if d.get("structure_id") is not None and d.get("lat") is not None:
            par[str(d["structure_id"])].append(d)
    now = dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")
    OUT.parent.mkdir(exist_ok=True)
    with OUT.open("w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["structure_id", "lat", "lon", "label", "label_confidence", "structure_start_date",
                    "structure_end_date", "nb_detections", "derniere_detection", "zone_requete", "extracted_at"])
        for sid, ds in par.items():
            last = max(ds, key=lambda x: x.get("detection_date") or "")
            w.writerow([sid, round(statistics.median(float(x["lat"]) for x in ds), 5),
                        round(statistics.median(float(x["lon"]) for x in ds), 5),
                        last.get("label"), last.get("label_confidence"), last.get("structure_start_date"),
                        last.get("structure_end_date"), len(ds), last.get("detection_date"), zone, now])
    labels = defaultdict(int)
    for ds in par.values():
        labels[max(ds, key=lambda x: x.get("detection_date") or "").get("label")] += 1
    print(f"OK : {len(det)} détections -> {len(par)} structures ({dict(labels)}) dans {OUT} [{zone}]")


if __name__ == "__main__":
    main()
