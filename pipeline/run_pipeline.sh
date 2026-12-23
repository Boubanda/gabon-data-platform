#!/usr/bin/env bash
# =====================================================
# Pipeline complet, version cloud (une seule commande, un seul conteneur)
#   1. ingestion   : API PortWatch (FMI) et API Global Fishing Watch -> CSV
#   2. data lake   : CSV -> Azure Data Lake (historique par source et par jour)
#      (repli PAR SOURCE : si une API est indisponible, on reprend sa dernière ingestion du Data Lake)
#   3. load_raw    : CSV -> PostgreSQL raw + contrôles volume/fraîcheur
#   4. dbt build   : référentiel + modèles + tests
# Si une ingestion a échoué, les étapes 3-4 tournent quand même sur les dernières données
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

SOURCES_EN_ECHEC=""

# ingest_source <nom> <commande d'ingestion...>
ingest_source() {
  local source="$1"; shift
  echo "=== Ingestion $source ==="
  if "$@"; then
    if [ -n "${AZ_STORAGE_CONNECTION_STRING:-}" ]; then
      python scripts/upload_datalake.py "$source"
    else
      echo "AZ_STORAGE_CONNECTION_STRING absent : dépôt Data Lake ignoré"
    fi
  else
    SOURCES_EN_ECHEC="$SOURCES_EN_ECHEC $source"
    echo "!!! Ingestion $source impossible : repli sur sa dernière ingestion du Data Lake"
    python scripts/download_latest_datalake.py "$source" || echo "!!! Aucun repli disponible pour $source"
  fi
}

echo "=== 1-2/4 Ingestion des sources + Data Lake ==="
ingest_source portwatch python scripts/ingest_portwatch.py --country GAB
if [ -n "${GFW_TOKEN:-}" ]; then
  # Événements AIS + radar, puis plateformes offshore (non bloquant : en cas d'échec, la dernière
  # version reste en base, les plateformes bougent très peu)
  ingest_source gfw bash -c 'python scripts/ingest_gfw.py && { python scripts/ingest_gfw_infra.py || echo "!!! Plateformes offshore : ingestion impossible, version précédente conservée"; python scripts/ingest_gfw_identity.py || echo "!!! Identité des navires : ingestion impossible, version précédente conservée"; }'
else
  echo "GFW_TOKEN absent : source Global Fishing Watch ignorée"
fi

echo "=== 3/4 Chargement raw + contrôles ==="
python scripts/load_raw.py

echo "=== 4/4 dbt build (référentiel, modèles, tests) ==="
cd dbt_gabon
dbt build --profiles-dir . --target azure --target-path /tmp/dbt_target --log-path /tmp/dbt_logs

echo "=== 5/5 Alertes par e-mail (nouveautés uniquement) ==="
cd /app
# Une panne d'envoi d'e-mail ne doit pas faire échouer le pipeline : les données sont déjà à jour.
python scripts/notify.py || echo "!!! Envoi des alertes impossible (voir ci-dessus) : à vérifier"

if [ -n "$SOURCES_EN_ECHEC" ]; then
  echo "=== Pipeline terminé SUR LES DONNÉES PRÉCÉDENTES pour :$SOURCES_EN_ECHEC (à surveiller) ==="
  exit 1
fi
echo "=== Pipeline terminé avec succès ==="
