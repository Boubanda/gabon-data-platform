"""Noms et statut des aires marines protégées (AMP) traversées par les événements GFW au Gabon.

Chaque événement Global Fishing Watch indique les AMP où il a lieu (payload -> regions -> mpa), et parmi elles
celles où la pêche est interdite (mpaNoTake) ou partiellement interdite (mpaNoTakePartial), d'après la base
mondiale WDPA (Protected Planet). Ce script récupère le nom de ces AMP via l'API Regions :
  GET /v3/datasets/public-mpa-all/context-layers   (liste mondiale : id, label, name)

Entrée : data/gfw_events.csv (produit par ingest_gfw.py). Sortie : data/gfw_mpa.csv (une ligne par AMP).
Variable d'environnement : GFW_TOKEN.
"""
import csv
import datetime as dt
import json
import os
import sys
import urllib.request
from collections import Counter
from pathlib import Path

URL = "https://gateway.api.globalfishingwatch.org/v3/datasets/public-mpa-all/context-layers"
EVENTS = Path("data/gfw_events.csv")
OUT = Path("data/gfw_mpa.csv")
UA = "gabon-maritime-intelligence/0.1 (student project; python)"
csv.field_size_limit(10**9)


def main() -> None:
    tok = os.environ.get("GFW_TOKEN", "").strip().strip("'\"")
    if not tok:
        sys.exit("GFW_TOKEN absent (azure/secrets.env)")
    if not EVENTS.exists():
        sys.exit(f"{EVENTS} absent : lancer d'abord ingest_gfw.py")

    vus, no_take, partiel, peche = Counter(), set(), set(), Counter()
    with EVENTS.open(encoding="utf-8") as f:
        for row in csv.DictReader(f):
            reg = json.loads(row["payload"]).get("regions") or {}
            for i in reg.get("mpa") or []:
                vus[str(i)] += 1
                if row["event_type"] == "fishing":
                    peche[str(i)] += 1
            no_take.update(str(i) for i in reg.get("mpaNoTake") or [])
            partiel.update(str(i) for i in reg.get("mpaNoTakePartial") or [])
    if not vus:
        sys.exit("Aucun événement dans une AMP : rien à faire")

    req = urllib.request.Request(URL, headers={"Authorization": f"Bearer {tok}", "Accept": "application/json",
                                               "User-Agent": UA})
    with urllib.request.urlopen(req, timeout=120) as r:
        liste = json.loads(r.read())
    if isinstance(liste, dict):
        liste = liste.get("entries") or liste.get("data") or []
    noms = {str(x.get("id")): x for x in liste}
    print(f"API Regions : {len(noms)} AMP dans le monde ; {len(vus)} traversées par nos événements")

    now = dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")
    with OUT.open("w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["mpa_id", "label", "name", "no_take", "no_take_partiel", "extracted_at"])
        for i in sorted(vus, key=lambda k: -vus[k]):
            x = noms.get(i, {})
            w.writerow([i, x.get("label") or "", x.get("name") or "", i in no_take, i in partiel, now])
            print(f"  {i:>10} | {(x.get('label') or '?')[:60]:60} | événements={vus[i]:>5} pêche={peche[i]:>5}"
                  f" | interdite={'oui' if i in no_take else ('partielle' if i in partiel else 'non')}")
    print(f"OK : {OUT}")


if __name__ == "__main__":
    main()
