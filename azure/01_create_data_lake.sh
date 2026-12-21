#!/usr/bin/env bash
# =====================================================
# Étape 5.2 : créer le Data Lake Azure et y déposer les fichiers bruts
# Lancement : docker compose run --rm --entrypoint bash az azure/01_create_data_lake.sh
# =====================================================
set -euo pipefail

CONFIG=azure/config.env

# Le nom d'un compte de stockage doit être UNIQUE dans tout Azure (3-24 caractères, minuscules/chiffres).
# On le génère une seule fois, puis on le garde dans azure/config.env pour les étapes suivantes.
if [ ! -f "$CONFIG" ]; then
  cat > "$CONFIG" <<CONF
AZ_RG=rg-gabon-data
AZ_LOCATION=francecentral
AZ_STORAGE=stgabondata$(tr -dc 'a-z0-9' </dev/urandom | head -c 6)
CONF
fi
source "$CONFIG"
echo "Groupe de ressources : $AZ_RG | Région : $AZ_LOCATION | Stockage : $AZ_STORAGE"

echo "1/4 Groupe de ressources (le « dossier » qui contiendra toutes les ressources du projet)"
# Le groupe garde sa région d'origine (simple étiquette) ; on ne le recrée que s'il n'existe pas
if [ "$(az group exists --name "$AZ_RG")" = "true" ]; then
  echo "Le groupe $AZ_RG existe déjà : on le réutilise."
else
  az group create --name "$AZ_RG" --location "$AZ_LOCATION" \
    --tags projet=gabon-data-platform --output table
fi

echo "2/4 Compte de stockage Data Lake Gen2 (hns = espace de noms hiérarchique = vrais dossiers)"
az storage account create \
  --name "$AZ_STORAGE" --resource-group "$AZ_RG" --location "$AZ_LOCATION" \
  --sku Standard_LRS --kind StorageV2 --hns true \
  --min-tls-version TLS1_2 --allow-blob-public-access false \
  --tags projet=gabon-data-platform --output table

echo "3/4 Conteneur 'raw' (la couche brute, comme le schéma raw dans PostgreSQL)"
az storage fs create --name raw --account-name "$AZ_STORAGE" --auth-mode key --output table

echo "4/4 Dépôt des CSV PortWatch, rangés par date d'ingestion (partitionnement)"
DAY=$(date -u +%Y-%m-%d)
az storage blob upload-batch \
  --account-name "$AZ_STORAGE" --auth-mode key \
  --destination raw --destination-path "portwatch/ingestion_date=$DAY" \
  --source data --pattern "portwatch_*.csv" --overwrite --output table

echo "Contenu du Data Lake :"
az storage fs file list --file-system raw --account-name "$AZ_STORAGE" --auth-mode key \
  --query "[].{fichier:name, taille:contentLength}" --output table
