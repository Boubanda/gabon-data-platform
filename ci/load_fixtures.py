"""
CI : charge l'échantillon ci/fixtures/ dans la couche raw du PostgreSQL de test (service GitHub Actions).
Réutilise exactement la fonction de chargement de production (scripts/load_raw.py).
Variables d'environnement : PG_HOST, PG_PORT, PG_DB, PG_USER, PG_PASSWORD, PG_SSLMODE
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
from load_raw import connect, load_table  # noqa: E402

FIXTURES = Path(__file__).resolve().parent / "fixtures"
TABLES = {
    "portwatch_ports": FIXTURES / "portwatch_ports_gab.csv",
    "portwatch_daily": FIXTURES / "portwatch_daily_gab.csv",
    "gfw_events": FIXTURES / "gfw_events.csv",
    "gfw_sar": FIXTURES / "gfw_sar.csv",
    "gfw_infra": FIXTURES / "gfw_infra.csv",
    "gfw_identity": FIXTURES / "gfw_identity.csv",
}

conn = connect()
try:
    with conn.cursor() as cur:
        for table, path in TABLES.items():
            print(f"raw.{table} : {load_table(cur, table, path)} lignes (échantillon CI)")
    conn.commit()
finally:
    conn.close()
