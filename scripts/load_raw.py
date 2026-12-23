"""
Chargement des CSV dans la couche raw de PostgreSQL (local ou Azure).

Le CLIENT lit le fichier et l'envoie au serveur (COPY ... FROM STDIN) :
fonctionne avec un PostgreSQL managé (Azure), qui n'a pas accès à nos fichiers.

- Tables créées à partir de l'en-tête du CSV (toutes les colonnes en TEXT : couche brute)
- Idempotent : CREATE TABLE IF NOT EXISTS + TRUNCATE + COPY
- Contrôle de volume et de fraîcheur (remplace la tâche check_raw)

Variables d'environnement : PG_HOST, PG_PORT, PG_DB, PG_USER, PG_PASSWORD, PG_SSLMODE
"""
import csv
import os
import sys
from datetime import date
from pathlib import Path

import psycopg2

TABLES = {
    "portwatch_ports": Path("data/portwatch_ports_gab.csv"),
    "portwatch_daily": Path("data/portwatch_daily_gab.csv"),
    "gfw_events": Path("data/gfw_events.csv"),          # Global Fishing Watch (payload JSON)
    "gfw_sar": Path("data/gfw_sar.csv"),                # détections radar Sentinel-1 (avec / sans AIS)
    "gfw_infra": Path("data/gfw_infra.csv"),            # plateformes et structures offshore fixes
    "gfw_identity": Path("data/gfw_identity.csv"),      # identité des navires (API Vessels, registres)
}
MIN_ROWS = 15000      # en dessous : source incomplète
MAX_AGE_DAYS = 14     # au-delà : données trop anciennes
GFW_MIN_ROWS = 1000   # une année d'événements AIS au Gabon en compte ~13 000

csv.field_size_limit(10**8)   # les événements GFW (JSON) dépassent la limite par défaut du module csv


def connect():
    return psycopg2.connect(
        host=os.environ["PG_HOST"],
        port=os.environ.get("PG_PORT", "5432"),
        dbname=os.environ["PG_DB"],
        user=os.environ["PG_USER"],
        password=os.environ["PG_PASSWORD"],
        sslmode=os.environ.get("PG_SSLMODE", "prefer"),   # "require" sur Azure : connexion chiffrée
    )


def load_table(cur, table: str, path: Path) -> int:
    with path.open(encoding="utf-8") as f:
        header = next(csv.reader(f))
    cols_ddl = ", ".join(f'"{c}" TEXT' for c in header)
    cols = ", ".join(f'"{c}"' for c in header)

    cur.execute("CREATE SCHEMA IF NOT EXISTS raw")
    cur.execute(
        f"CREATE TABLE IF NOT EXISTS raw.{table} ({cols_ddl}, "
        f"ingested_at TIMESTAMPTZ NOT NULL DEFAULT now())"
    )
    cur.execute(f"TRUNCATE raw.{table}")
    with path.open(encoding="utf-8") as f:
        cur.copy_expert(f"COPY raw.{table} ({cols}) FROM STDIN WITH (FORMAT csv, HEADER true)", f)
    cur.execute(f"SELECT COUNT(*) FROM raw.{table}")
    return cur.fetchone()[0]


def main():
    conn = connect()
    try:
        with conn.cursor() as cur:
            for table, path in TABLES.items():
                if not path.exists():
                    print(f"raw.{table} : fichier {path} absent, table laissée telle quelle")
                    continue
                n = load_table(cur, table, path)
                print(f"raw.{table} : {n} lignes chargées depuis {path}")
                if table == "gfw_events" and n < GFW_MIN_ROWS:
                    sys.exit(f"ÉCHEC : GFW trop peu d'événements ({n} < {GFW_MIN_ROWS})")

            # Contrôles qualité AVANT de transformer
            cur.execute("SELECT COUNT(*), MAX(date)::date FROM raw.portwatch_daily")
            n, last_day = cur.fetchone()
        conn.commit()
    finally:
        conn.close()

    age = (date.today() - last_day).days
    print(f"Contrôle : {n} lignes, dernier jour = {last_day} ({age} jours)")
    if n < MIN_ROWS:
        sys.exit(f"ÉCHEC : trop peu de lignes ({n} < {MIN_ROWS}), source incomplète ?")
    if age > MAX_AGE_DAYS:
        sys.exit(f"ÉCHEC : données trop anciennes ({age} jours > {MAX_AGE_DAYS})")
    print("Contrôle OK")


if __name__ == "__main__":
    main()
