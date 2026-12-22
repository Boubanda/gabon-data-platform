#!/usr/bin/env bash
# =====================================================
# Étape 5.5 : déployer le pipeline dans Azure et le planifier chaque jour
#   1. Registre d'images (Azure Container Registry)
#   2. Construction de l'image DANS Azure (az acr build : pas de push depuis ton PC)
#   3. Environnement Container Apps (+ journaux)
#   4. Job planifié : lance le pipeline chaque jour à 6h UTC, puis s'éteint
# Lancement : docker compose run --rm --entrypoint bash az azure/04_deploy_job.sh
# Relançable sans risque : ce qui existe déjà est réutilisé ou mis à jour.
# =====================================================
set -euo pipefail
source azure/config.env
source azure/secrets.env

az config set extension.use_dynamic_install=yes_without_prompt --only-show-errors >/dev/null
az extension add --name containerapp --upgrade --only-show-errors >/dev/null 2>&1 || true

SUFFIX=$(echo "$AZ_STORAGE" | tail -c 7)
ACR="acrgabon${SUFFIX}"
ENV_NAME="cae-gabon-data"
JOB="job-gabon-pipeline"
# 2h17 UTC : heure creuse pour l'API PortWatch (saturée en journée). Minute « impaire » volontaire :
# beaucoup de tâches dans le monde démarrent pile à l'heure.
CRON="17 2 * * *"
# Version de l'image. Si IMAGE_TAG est fourni, l'image a déjà été envoyée depuis le PC
# (abonnements étudiants : la construction dans Azure, ACR Tasks, est bloquée).
TAG="${IMAGE_TAG:-gabon-pipeline:$(date -u +%Y%m%d-%H%M)}"

for kv in "AZ_ACR=$ACR" "AZ_CAE=$ENV_NAME" "AZ_JOB=$JOB"; do
  k=${kv%%=*}; grep -q "^$k=" azure/config.env && sed -i "s|^$k=.*|$kv|" azure/config.env || echo "$kv" >> azure/config.env
done

echo "=== 1/4 Registre d'images : $ACR ==="
if az acr show -n "$ACR" -g "$AZ_RG" >/dev/null 2>&1; then
  echo "Le registre existe déjà : on le réutilise."
else
  az acr create -n "$ACR" -g "$AZ_RG" -l "$AZ_LOCATION" --sku Standard \
    --tags projet=gabon-data-platform --output none
  echo "Registre créé."
fi

echo "=== 2/4 Image : $TAG ==="
if [ -n "${IMAGE_TAG:-}" ]; then
  REPO=${TAG%%:*}; VERSION=${TAG##*:}
  if az acr repository show-tags -n "$ACR" --repository "$REPO" -o tsv 2>/dev/null | grep -qx "$VERSION"; then
    echo "Image déjà présente dans le registre (envoyée depuis le PC)."
  else
    echo "ERREUR : $ACR.azurecr.io/$TAG introuvable. Envoie d'abord l'image avec docker push."
    exit 1
  fi
else
  az acr build -r "$ACR" -t "$TAG" -f pipeline.Dockerfile . --no-logs --output none
fi
echo "Image utilisée : $ACR.azurecr.io/$TAG"

echo "=== 3/4 Environnement Container Apps : $ENV_NAME ==="
if az containerapp env show -n "$ENV_NAME" -g "$AZ_RG" >/dev/null 2>&1; then
  echo "L'environnement existe déjà : on le réutilise."
else
  # Mode standard « ConsumptionOnly » (paiement à la seconde + franchise mensuelle gratuite).
  # Sans ce paramètre, Azure crée un environnement « Express », qui ne supporte pas les jobs.
  # On réutilise l'espace de journaux (Log Analytics) existant s'il y en a un.
  LAW=$(az monitor log-analytics workspace list -g "$AZ_RG" --query "[0].name" -o tsv)
  if [ -n "$LAW" ]; then
    LAW_ID=$(az monitor log-analytics workspace show -g "$AZ_RG" -n "$LAW" --query customerId -o tsv)
    LAW_KEY=$(az monitor log-analytics workspace get-shared-keys -g "$AZ_RG" -n "$LAW" --query primarySharedKey -o tsv)
    LOGS_ARGS=(--logs-destination log-analytics --logs-workspace-id "$LAW_ID" --logs-workspace-key "$LAW_KEY")
    echo "Journaux : espace existant $LAW réutilisé."
  else
    LOGS_ARGS=(--logs-destination log-analytics)
  fi
  az containerapp env create -n "$ENV_NAME" -g "$AZ_RG" -l "$AZ_LOCATION" \
    --environment-mode ConsumptionOnly "${LOGS_ARGS[@]}" \
    --tags projet=gabon-data-platform --output none
  echo "Environnement créé."
fi

echo "=== 3b/4 Identité gérée du job + droit de lecture sur le registre ==="
# On crée l'identité AVANT le job et on lui donne le rôle AcrPull sur le registre.
# (Avec une identité « système », elle n'existe qu'après la création du job : Azure ne peut
#  pas vérifier l'accès à l'image au moment de la création -> erreur « unable to pull image ».)
ID_NAME="id-gabon-pipeline"
if ! az identity show -n "$ID_NAME" -g "$AZ_RG" >/dev/null 2>&1; then
  az identity create -n "$ID_NAME" -g "$AZ_RG" -l "$AZ_LOCATION" --tags projet=gabon-data-platform --output none
  echo "Identité $ID_NAME créée."
fi
ID_RES=$(az identity show -n "$ID_NAME" -g "$AZ_RG" --query id -o tsv)
ID_PRINCIPAL=$(az identity show -n "$ID_NAME" -g "$AZ_RG" --query principalId -o tsv)
ACR_ID=$(az acr show -n "$ACR" -g "$AZ_RG" --query id -o tsv)

# Le rôle de lecture dépend du « mode d'attribution des rôles » du registre :
#  - mode classique (RBAC)          -> rôle AcrPull
#  - mode ABAC (registres récents)  -> AcrPull est IGNORÉ, il faut « Container Registry Repository Reader »
MODE=$(az acr show -n "$ACR" -g "$AZ_RG" --query roleAssignmentMode -o tsv 2>/dev/null || echo "")
if [ "$MODE" = "AbacRepositoryPermissions" ]; then
  PULL_ROLE="Container Registry Repository Reader"
else
  PULL_ROLE="AcrPull"
fi
echo "Mode du registre : ${MODE:-classique} -> rôle de lecture : $PULL_ROLE"

if [ -z "$(az role assignment list --assignee-object-id "$ID_PRINCIPAL" --scope "$ACR_ID" --role "$PULL_ROLE" --query "[0].id" -o tsv)" ]; then
  az role assignment create --assignee-object-id "$ID_PRINCIPAL" --assignee-principal-type ServicePrincipal \
    --role "$PULL_ROLE" --scope "$ACR_ID" --output none
  echo "Rôle « $PULL_ROLE » attribué. Attente de 60 s pour la propagation des droits..."
  sleep 60
else
  echo "Rôle « $PULL_ROLE » déjà attribué."
fi

echo "=== 4/4 Job planifié : $JOB (tous les jours à $CRON, UTC) ==="
# Une création ratée peut laisser un job « en échec » : on le supprime pour repartir proprement.
STATE=$(az containerapp job show -n "$JOB" -g "$AZ_RG" --query properties.provisioningState -o tsv 2>/dev/null || echo "")
if [ -n "$STATE" ] && [ "$STATE" != "Succeeded" ]; then
  echo "Job trouvé dans l'état « $STATE » (tentative précédente ratée) : suppression..."
  az containerapp job delete -n "$JOB" -g "$AZ_RG" --yes --output none
  STATE=""
fi

use_acr_admin() {
  # Solution de repli : identifiants « admin » du registre, stockés comme secret du job.
  echo "Repli : accès au registre par identifiants admin (secret du job)."
  az acr update -n "$ACR" --admin-enabled true --output none
  ACR_USER=$(az acr credential show -n "$ACR" --query username -o tsv)
  ACR_PASS=$(az acr credential show -n "$ACR" --query "passwords[0].value" -o tsv)
}

if [ "$STATE" = "Succeeded" ]; then
  echo "Le job existe déjà : mise à jour de l'image."
  if ! az containerapp job update -n "$JOB" -g "$AZ_RG" --image "$ACR.azurecr.io/$TAG" \
       --cron-expression "$CRON" --replica-retry-limit 0 --output none; then
    use_acr_admin
    az containerapp job registry set -n "$JOB" -g "$AZ_RG" --server "$ACR.azurecr.io" \
      --username "$ACR_USER" --password "$ACR_PASS" --output none
    az containerapp job update -n "$JOB" -g "$AZ_RG" --image "$ACR.azurecr.io/$TAG" \
      --cron-expression "$CRON" --output none
  fi
  # Les secrets sont rafraîchis à chaque déploiement (sinon un secret mal enregistré reste faux).
  az containerapp job secret set -n "$JOB" -g "$AZ_RG" \
    --secrets "pg-password=$AZ_PG_PASSWORD" "storage-cs=$AZ_STORAGE_CONNECTION_STRING" "gfw-token=$GFW_TOKEN" "smtp-password=${SMTP_PASSWORD:-non-configure}" --output none
  az containerapp job update -n "$JOB" -g "$AZ_RG" \
    --set-env-vars "GFW_TOKEN=secretref:gfw-token" "SMTP_PASSWORD=secretref:smtp-password" \
                   "SMTP_USER=${SMTP_USER:-}" "NOTIFY_TO=${NOTIFY_TO:-}" --output none
  echo "Secrets du job rafraîchis (PostgreSQL, Data Lake, Global Fishing Watch)."
  echo "Job mis à jour."
else
  # Les droits Azure (AcrPull) peuvent mettre plusieurs minutes à se propager :
  # on réessaie la création jusqu'à 3 fois, à 60 s d'intervalle.
  CREATED_JOB=""
  for TRY in 1 2 3; do
    if az containerapp job create -n "$JOB" -g "$AZ_RG" --environment "$ENV_NAME" \
      --trigger-type Schedule --cron-expression "$CRON" \
      --replica-timeout 1800 --replica-retry-limit 0 \
      --parallelism 1 --replica-completion-count 1 \
      --image "$ACR.azurecr.io/$TAG" --cpu 0.5 --memory 1.0Gi \
      --mi-user-assigned "$ID_RES" --registry-server "$ACR.azurecr.io" --registry-identity "$ID_RES" \
      --secrets "pg-password=$AZ_PG_PASSWORD" "storage-cs=$AZ_STORAGE_CONNECTION_STRING" "gfw-token=$GFW_TOKEN" "smtp-password=${SMTP_PASSWORD:-non-configure}" \
      --env-vars "AZ_PG_SERVER=$AZ_PG_SERVER" "AZ_PG_ADMIN=$AZ_PG_ADMIN" "AZ_PG_DB=$AZ_PG_DB" \
                 "AZ_PG_PASSWORD=secretref:pg-password" \
                 "AZ_STORAGE_CONNECTION_STRING=secretref:storage-cs" \
                 "GFW_TOKEN=secretref:gfw-token" \
                 "SMTP_PASSWORD=secretref:smtp-password" "SMTP_USER=${SMTP_USER:-}" "NOTIFY_TO=${NOTIFY_TO:-}" \
      --tags projet=gabon-data-platform --output none; then
      CREATED_JOB=1; break
    fi
    echo "Tentative $TRY échouée (droits pas encore propagés ?). Nouvel essai dans 60 s..."
    sleep 60
  done
  if [ -z "$CREATED_JOB" ]; then
    use_acr_admin
    az containerapp job create -n "$JOB" -g "$AZ_RG" --environment "$ENV_NAME" \
      --trigger-type Schedule --cron-expression "$CRON" \
      --replica-timeout 1800 --replica-retry-limit 0 \
      --parallelism 1 --replica-completion-count 1 \
      --image "$ACR.azurecr.io/$TAG" --cpu 0.5 --memory 1.0Gi \
      --mi-user-assigned "$ID_RES" \
      --registry-server "$ACR.azurecr.io" --registry-username "$ACR_USER" --registry-password "$ACR_PASS" \
      --secrets "pg-password=$AZ_PG_PASSWORD" "storage-cs=$AZ_STORAGE_CONNECTION_STRING" "gfw-token=$GFW_TOKEN" "smtp-password=${SMTP_PASSWORD:-non-configure}" \
      --env-vars "AZ_PG_SERVER=$AZ_PG_SERVER" "AZ_PG_ADMIN=$AZ_PG_ADMIN" "AZ_PG_DB=$AZ_PG_DB" \
                 "AZ_PG_PASSWORD=secretref:pg-password" \
                 "AZ_STORAGE_CONNECTION_STRING=secretref:storage-cs" \
                 "GFW_TOKEN=secretref:gfw-token" \
                 "SMTP_PASSWORD=secretref:smtp-password" "SMTP_USER=${SMTP_USER:-}" "NOTIFY_TO=${NOTIFY_TO:-}" \
      --tags projet=gabon-data-platform --output none
  fi
  echo "Job créé."
fi

# « --replica-retry-limit 0 » est ignoré par la CLI (0 traité comme vide) : on le force via l'API REST.
bash azure/05_set_retry_limit.sh

echo
echo "Lancement d'une exécution de test immédiate..."
az containerapp job start -n "$JOB" -g "$AZ_RG" --query name -o tsv
echo
echo "Suivre l'exécution : docker compose run --rm az containerapp job execution list -n $JOB -g $AZ_RG -o table"
