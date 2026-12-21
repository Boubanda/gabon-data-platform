#!/usr/bin/env bash
# Crée (ou met à jour) le compte PostgreSQL LECTURE SEULE utilisé par le tableau de bord en ligne.
# Principe du moindre privilège : l'application publique ne doit jamais utiliser le compte administrateur.
# Lancement (image postgres officielle, qui contient psql) :
#   docker run --rm -v "${PWD}:/w" -w /w postgres:16 bash azure/06_create_dashboard_reader.sh
set -euo pipefail
source azure/secrets.env

if [ -z "${AZ_PG_READER_PASSWORD:-}" ]; then
  AZ_PG_READER_PASSWORD=$(head -c 200 /dev/urandom | base64 | tr -dc 'A-Za-z0-9' | head -c 28)
  echo "AZ_PG_READER_PASSWORD='$AZ_PG_READER_PASSWORD'" >> azure/secrets.env
  echo "Mot de passe du compte lecteur généré et ajouté à azure/secrets.env (jamais affiché)."
fi

export PGHOST="$AZ_PG_SERVER.postgres.database.azure.com" PGPORT=5432 PGDATABASE="$AZ_PG_DB"
export PGUSER="$AZ_PG_ADMIN" PGPASSWORD="$AZ_PG_PASSWORD" PGSSLMODE=require PGCONNECT_TIMEOUT=15

if ! psql -tAc "select 1" >/dev/null 2>&1; then
  echo "Connexion impossible à PostgreSQL Azure. Ton adresse IP a peut-être changé :"
  echo "  docker compose run --rm --entrypoint bash az azure/02_create_postgres.sh   (met à jour la règle de pare-feu)"
  exit 1
fi

psql -v ON_ERROR_STOP=1 -v pw="$AZ_PG_READER_PASSWORD" -v admin="$AZ_PG_ADMIN" -q <<'SQL'
SELECT NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'dashboard_reader') AS absent \gset
\if :absent
  CREATE ROLE dashboard_reader LOGIN PASSWORD :'pw';
\else
  ALTER ROLE dashboard_reader LOGIN PASSWORD :'pw';
\endif
GRANT CONNECT ON DATABASE gabon_data TO dashboard_reader;

-- Lecture seule sur les schémas publiés par dbt (pas d'accès à raw : les vues dbt lisent raw avec les droits de leur propriétaire)
GRANT USAGE ON SCHEMA dbt_marts, dbt_referentiel, dbt_staging TO dashboard_reader;
GRANT SELECT ON ALL TABLES IN SCHEMA dbt_marts, dbt_referentiel, dbt_staging TO dashboard_reader;

-- dbt recrée les tables à chaque exécution : les droits doivent s'appliquer aussi aux FUTURES tables
ALTER DEFAULT PRIVILEGES FOR ROLE :"admin" IN SCHEMA dbt_marts       GRANT SELECT ON TABLES TO dashboard_reader;
ALTER DEFAULT PRIVILEGES FOR ROLE :"admin" IN SCHEMA dbt_referentiel GRANT SELECT ON TABLES TO dashboard_reader;
ALTER DEFAULT PRIVILEGES FOR ROLE :"admin" IN SCHEMA dbt_staging     GRANT SELECT ON TABLES TO dashboard_reader;
SQL

echo "Compte dashboard_reader prêt. Vérification de ses droits :"
PGUSER=dashboard_reader PGPASSWORD="$AZ_PG_READER_PASSWORD" psql -tAc \
  "select 'escales lisibles : ' || count(*) from dbt_marts.fct_gfw_port_visit"
if PGUSER=dashboard_reader PGPASSWORD="$AZ_PG_READER_PASSWORD" psql -tAc \
     "create table dbt_marts.test_ecriture(x int)" >/dev/null 2>&1; then
  echo "ATTENTION : le compte lecteur peut écrire !"; exit 1
else
  echo "écriture refusée : OK (lecture seule confirmée)"
fi
