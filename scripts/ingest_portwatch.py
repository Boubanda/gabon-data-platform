"""
Ingestion de données RÉELLES : IMF PortWatch (FMI + Université d'Oxford).
Escales et volumes d'import/export estimés, par port et par jour, depuis 2019,
calculés à partir de données AIS satellite.

Source : IMF PortWatch (portwatch.imf.org), données du UN Global Platform.
Licence : réutilisation autorisée avec attribution au FMI.

Usage :
    python scripts/ingest_portwatch.py                  # Gabon (~17 000 lignes)
    python scripts/ingest_portwatch.py --country ALL    # monde entier (~6 millions de lignes)
    python scripts/ingest_portwatch.py --since 2026-12-01   # incrémental : seulement les nouveaux jours

Ce que fait ce script (le cœur du module 2) :
  1. appelle une API REST (ArcGIS FeatureServer)
  2. pagine : l'API renvoie au plus 5 000 lignes par appel
  3. réessaie automatiquement en cas d'erreur réseau
  4. écrit un CSV dans data/ avec la date d'extraction (traçabilité)
"""
import argparse
import csv
import json
import random
import re
import time
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

BASE = "https://services9.arcgis.com/weJ1QsnbMYJlCHdG/arcgis/rest/services/"
DAILY_URL = BASE + "Daily_Ports_Data/FeatureServer/0/query"
PORTS_URL = BASE + "PortWatch_ports_database/FeatureServer/0/query"
PAGE_SIZE = 5000


def retry_after_seconds(err) -> int:
    """Lit le délai demandé par l'API (« Retry after 60 sec ») ; 60 s par défaut."""
    match = re.search(r"[Rr]etry after (\d+)", str(err))
    return int(match.group(1)) if match else 60


def get_json(url: str, params: dict, retries: int = 8) -> dict:
    """Appel HTTP GET avec réessais.

    - Quota dépassé (erreur 429) : on attend le délai demandé par l'API (+ marge aléatoire).
      Dans le cloud, l'adresse IP de sortie est partagée avec d'autres clients : le quota
      par minute de l'API peut déjà être consommé par d'autres.
    - Autres erreurs : attente exponentielle (2 s, 4 s, 8 s...).
    """
    full = url + "?" + urllib.parse.urlencode(params)
    for attempt in range(1, retries + 1):
        try:
            with urllib.request.urlopen(full, timeout=60) as resp:
                data = json.loads(resp.read().decode("utf-8"))
            if "error" in data:
                raise RuntimeError(data["error"])
            return data
        except Exception as e:  # réseau, timeout, erreur API
            if attempt == retries:
                raise
            is_quota = "429" in str(e) or "Too many requests" in str(e)
            wait = retry_after_seconds(e) + random.randint(5, 20) if is_quota else min(2 ** attempt, 60)
            kind = "quota de l'API dépassé" if is_quota else f"erreur : {e}"
            print(f"  ! {kind} (essai {attempt}/{retries}), nouvel essai dans {wait} s...", flush=True)
            time.sleep(wait)


def fetch_all(url: str, where: str) -> tuple[list[str], list[dict]]:
    """Récupère toutes les lignes, page par page."""
    rows, offset, fields = [], 0, None
    while True:
        data = get_json(url, {
            "where": where,
            "outFields": "*",
            "returnGeometry": "false",
            "orderByFields": "ObjectId",
            "resultOffset": offset,
            "resultRecordCount": PAGE_SIZE,
            "maxRecordCountFactor": 5,
            "f": "json",
        })
        if fields is None:
            fields = [f["name"] for f in data["fields"]]
        page = [f["attributes"] for f in data.get("features", [])]
        rows.extend(page)
        offset += len(page)
        print(f"  {offset:>9,} lignes récupérées".replace(",", " "))
        if not page or not data.get("exceededTransferLimit"):
            return fields, rows


def write_csv(path: Path, fields: list[str], rows: list[dict], extracted_at: str):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(fields + ["extracted_at"])
        for r in rows:
            w.writerow([r.get(k) for k in fields] + [extracted_at])
    print(f"  -> {len(rows):,} lignes écrites dans {path}".replace(",", " "))


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--country", default="GAB", help="code ISO3 (GAB, CMR...) ou ALL")
    p.add_argument("--since", help="date AAAA-MM-JJ : ne récupère que les jours à partir de cette date")
    args = p.parse_args()

    extracted_at = datetime.now(timezone.utc).isoformat(timespec="seconds")
    tag = args.country.lower()

    filters = [] if args.country == "ALL" else [f"ISO3='{args.country}'"]
    if args.since:
        filters.append(f"date >= DATE '{args.since}'")
    where = " AND ".join(filters) or "1=1"

    print(f"1/2 Référentiel des ports ({args.country})")
    fields, rows = fetch_all(PORTS_URL, filters[0] if args.country != "ALL" else "1=1")
    write_csv(Path(f"data/portwatch_ports_{tag}.csv"), fields, rows, extracted_at)

    print(f"2/2 Activité quotidienne des ports (filtre : {where})")
    t0 = time.time()
    fields, rows = fetch_all(DAILY_URL, where)
    write_csv(Path(f"data/portwatch_daily_{tag}.csv"), fields, rows, extracted_at)
    print(f"Terminé en {time.time() - t0:.0f} s")


if __name__ == "__main__":
    main()
