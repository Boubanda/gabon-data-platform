"""
DAG : pipeline quotidien des ports du Gabon (données réelles IMF PortWatch)

Chaque matin à 6h00 :
  ingest  ->  load_raw  ->  check_raw  ->  dbt_build

- ingest    : appel de l'API PortWatch, écriture des CSV
- load_raw  : chargement idempotent dans la couche raw (PostgreSQL)
- check_raw : contrôle du volume et de la fraîcheur AVANT de transformer
- dbt_build : modèles staging + étoile (dim/fct/agg) ET 17 tests dbt

Si une étape échoue, les suivantes ne se lancent pas
(on ne publie jamais des indicateurs construits sur des données douteuses).
"""
import os
import subprocess
from datetime import datetime, timedelta
from pathlib import Path

from airflow.sdk import dag, task

PROJECT = Path("/opt/airflow/project")
DBT = "/opt/dbt_venv/bin/dbt"


def get_connection():
    """Connexion à la base gabon_data (psycopg2 ou psycopg 3 selon l'image)."""
    params = dict(
        host=os.environ["GABON_DB_HOST"],
        dbname=os.environ["GABON_DB_NAME"],
        user=os.environ["GABON_DB_USER"],
        password=os.environ["GABON_DB_PASSWORD"],
    )
    try:
        import psycopg2
        return psycopg2.connect(**params)
    except ImportError:
        import psycopg
        return psycopg.connect(**params)


def run_sql_file(name: str):
    """Exécute un fichier SQL du projet (en ignorant les commandes psql comme \\timing)."""
    lines = (PROJECT / "sql" / name).read_text(encoding="utf-8").splitlines()
    sql = "\n".join(l for l in lines if not l.lstrip().startswith("\\"))
    conn = get_connection()
    try:
        with conn.cursor() as cur:
            cur.execute(sql)
        conn.commit()
    finally:
        conn.close()
    print(f"{name} exécuté")


def scalar(query: str):
    conn = get_connection()
    try:
        with conn.cursor() as cur:
            cur.execute(query)
            return cur.fetchone()[0]
    finally:
        conn.close()


@dag(
    dag_id="gabon_portwatch_daily",
    schedule="0 6 * * *",              # tous les jours à 6h00 (UTC)
    start_date=datetime(2026, 12, 1),
    catchup=False,                     # ne pas rattraper les jours passés
    default_args={"retries": 2, "retry_delay": timedelta(minutes=5)},
    tags=["gabon", "portwatch", "ports"],
)
def gabon_portwatch_daily():

    @task
    def ingest():
        """Appelle l'API PortWatch et écrit les CSV dans data/."""
        subprocess.run(
            ["python", "scripts/ingest_portwatch.py", "--country", "GAB"],
            cwd=PROJECT, check=True,
        )

    @task
    def load_raw():
        run_sql_file("05_raw_portwatch.sql")
        n = scalar("SELECT COUNT(*) FROM raw.portwatch_daily")
        print(f"{n} lignes dans raw.portwatch_daily")

    @task
    def check_raw():
        """Bloque le pipeline si la source est incomplète ou trop ancienne."""
        n = scalar("SELECT COUNT(*) FROM raw.portwatch_daily")
        last_day = scalar("SELECT MAX(date)::date FROM raw.portwatch_daily")
        print(f"raw.portwatch_daily : {n} lignes, dernier jour = {last_day}")

        if n < 15000:
            raise ValueError(f"Trop peu de lignes ({n}) : source incomplète ?")
        if (datetime.now().date() - last_day).days > 14:
            raise ValueError(f"Données trop anciennes : dernier jour = {last_day}")

    @task
    def dbt_build():
        """Construit les modèles dbt et exécute leurs tests (échoue si un test échoue)."""
        subprocess.run(
            [DBT, "build", "--profiles-dir", ".",
             # Dossiers de travail propres à Airflow : on ne partage pas target/ et logs/
             # avec le conteneur dbt manuel (fichiers créés par root -> PermissionError)
             "--target-path", "/tmp/dbt_target",
             "--log-path", "/tmp/dbt_logs"],
            cwd=PROJECT / "dbt_gabon", check=True,
        )

    ingest() >> load_raw() >> check_raw() >> dbt_build()


gabon_portwatch_daily()
