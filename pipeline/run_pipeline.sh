#!/usr/bin/env bash
# =====================================================
# Pipeline complet, version cloud (une seule commande, un seul conteneur)
#   1. ingest      : API PortWatch -> CSV
#   2. data lake   : CSV -> Azure Data Lake (historique par jour)
#      (repli : si l'API est indisponible, on reprend la dernière ingestion du Data Lake)
#   3. load_raw    : CSV -> PostgreSQL raw + contrôles volume/fraîcheur
#   4. dbt build   : modèle en étoile + 17 tests
# Si l'ingestion a échoué, les étapes 3-4 tournent quand même sur les dernières données
# disponibles, puis le job se termine en ÉCHEC pour que l'incident reste visible.
# =====================================================
set -euo pipefail
cd /app

# Connexion PostgreSQL Azure, déduite de azure/secrets.env
export PG_HOST="${PG_HOST:-${AZ_PG_SERVER}.postgres.database.azure.com}"
export PG_USER="${PG_USER:-$AZ_PG_ADMIN}"
export PG_PASSWORD="${PG_PASSWORD:-$AZ_PG_PASSWORD}"
export PG_DB="${PG_DB:-$AZ_PG_DB}"
export PG_SSLMODE="${PG_SSLMODE:-require}"

INGEST_OK=1

echo "=== 1/4 Ingestion API PortWatch ==="
if python scripts/ingest_portwatch.py --country GAB; then
  echo "=== 2/4 Dépôt dans le Data Lake ==="
  if [ -n "${AZ_STORAGE_CONNECTION_STRING:-}" ]; then
    python scripts/upload_datalake.py
  else
    echo "AZ_STORAGE_CONNECTION_STRING absent : étape ignorée"
  fi
else
  INGEST_OK=0
  echo "!!! Ingestion impossible (source indisponible) : repli sur la dernière ingestion du Data Lake"
  echo "=== 2/4 Récupération depuis le Data Lake ==="
  python scripts/download_latest_datalake.py
fi

echo "=== 3/4 Chargement raw + contrôles ==="
python scripts/load_raw.py

echo "=== 4/4 dbt build (modèles + tests) ==="
cd dbt_gabon
dbt build --profiles-dir . --target azure --target-path /tmp/dbt_target --log-path /tmp/dbt_logs

if [ "$INGEST_OK" -eq 0 ]; then
  echo "=== Pipeline terminé SUR LES DONNÉES PRÉCÉDENTES : ingestion en échec (à surveiller) ==="
  exit 1
fi
echo "=== Pipeline terminé avec succès ==="
