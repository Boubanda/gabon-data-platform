#!/usr/bin/env bash
# Déploie le tableau de bord Streamlit sur Azure Container Apps (lien public HTTPS).
#   - même environnement que le job (cae-gabon-data), même identité pour lire l'image dans le registre
#   - min-replicas 0 : l'application s'éteint quand personne ne l'utilise (coût quasi nul)
#   - connexion à PostgreSQL avec le compte LECTURE SEULE dashboard_reader (secret de l'application)
# Lancement : docker compose run --rm -e IMAGE_TAG=gabon-dashboard:0.3 --entrypoint bash az azure/07_deploy_dashboard.sh
set -euo pipefail
source azure/config.env
source azure/secrets.env
az config set extension.use_dynamic_install=yes_without_prompt --only-show-errors >/dev/null

APP="app-gabon-dashboard"
TAG="${IMAGE_TAG:?Donne IMAGE_TAG, ex. gabon-dashboard:0.3}"
IMAGE="$AZ_ACR.azurecr.io/$TAG"
: "${AZ_PG_READER_PASSWORD:?Lance d abord azure/06_create_dashboard_reader.sh}"

REPO="${TAG%%:*}"; VERSION="${TAG##*:}"
if ! az acr repository show-tags -n "$AZ_ACR" --repository "$REPO" -o tsv 2>/dev/null | grep -qx "$VERSION"; then
  echo "Image $IMAGE absente du registre : construis-la et envoie-la d'abord (docker build + docker push)."; exit 1
fi
ID_RES=$(az identity show -g "$AZ_RG" -n id-gabon-pipeline --query id -o tsv)
ENV_VARS=("DB_HOST=$AZ_PG_SERVER.postgres.database.azure.com" "DB_PORT=5432" "DB_NAME=$AZ_PG_DB"
          "DB_USER=dashboard_reader" "DB_PASSWORD=secretref:db-reader-password" "DB_SSLMODE=require")

if az containerapp show -n "$APP" -g "$AZ_RG" --query name -o tsv >/dev/null 2>&1; then
  echo "L'application existe : mise à jour (secret, image, variables)."
  az containerapp secret set -n "$APP" -g "$AZ_RG" --secrets "db-reader-password=$AZ_PG_READER_PASSWORD" --output none
  az containerapp update -n "$APP" -g "$AZ_RG" --image "$IMAGE" --set-env-vars "${ENV_VARS[@]}" --output none
else
  echo "Création de l'application $APP..."
  az containerapp create -n "$APP" -g "$AZ_RG" --environment "$AZ_CAE" \
    --image "$IMAGE" --user-assigned "$ID_RES" \
    --registry-server "$AZ_ACR.azurecr.io" --registry-identity "$ID_RES" \
    --ingress external --target-port 8501 --transport auto \
    --min-replicas 0 --max-replicas 1 --cpu 0.5 --memory 1.0Gi \
    --secrets "db-reader-password=$AZ_PG_READER_PASSWORD" \
    --env-vars "${ENV_VARS[@]}" \
    --tags projet=gabon-data-platform --output none
fi

URL=$(az containerapp show -n "$APP" -g "$AZ_RG" --query properties.configuration.ingress.fqdn -o tsv)
echo
echo "Tableau de bord en ligne : https://$URL"
echo "(premier chargement : 10 à 30 s, le temps que l'application démarre)"
