#!/usr/bin/env bash
# Autorise GitHub Actions (ce dépôt, branche main) à déployer dans Azure, SANS mot de passe (OIDC).
#   1. une « application » Microsoft Entra ID qui représente GitHub Actions
#   2. une identité fédérée : Azure accepte les jetons GitHub pour repo:Boubanda/gabon-data-platform, branche main
#   3. des droits limités au groupe de ressources du projet (Contributor) et au registre (AcrPush)
# Lancement : docker compose run --rm --entrypoint bash az azure/08_github_oidc.sh
set -euo pipefail
source azure/config.env

REPO="Boubanda/gabon-data-platform"
# GitHub peut émettre le « sujet » du jeton avec les identifiants numériques immuables du compte et du dépôt
# (repo:Boubanda@<id>/gabon-data-platform@<id>:ref:refs/heads/main). Le sujet exact se lit dans les logs
# de l'étape « Connexion à Azure » (« Subject Claim ») et se passe via OIDC_SUBJECT.
SUBJECT="${OIDC_SUBJECT:-repo:$REPO:ref:refs/heads/main}"
CRED_NAME="${OIDC_CRED_NAME:-github-main}"
APP_NAME="gh-actions-gabon-data-platform"
SUB=$(az account show --query id -o tsv)
TENANT=$(az account show --query tenantId -o tsv)

APP_ID=$(az ad app list --display-name "$APP_NAME" --query "[0].appId" -o tsv)
if [ -z "$APP_ID" ]; then
  if ! APP_ID=$(az ad app create --display-name "$APP_NAME" --query appId -o tsv 2>/tmp/err); then
    echo "Création de l'application refusée par l'annuaire (tenant) :"
    cat /tmp/err
    echo "-> L'école interdit sans doute aux étudiants de créer des applications. Il faudra une autre méthode."
    exit 1
  fi
  echo "Application créée."
else
  echo "Application déjà existante : réutilisée."
fi

az ad sp show --id "$APP_ID" >/dev/null 2>&1 || az ad sp create --id "$APP_ID" --output none
SP_OID=$(az ad sp show --id "$APP_ID" --query id -o tsv)

if [ -z "$(az ad app federated-credential list --id "$APP_ID" --query "[?name=='$CRED_NAME'].name" -o tsv)" ]; then
  az ad app federated-credential create --id "$APP_ID" --parameters "{
    \"name\": \"$CRED_NAME\",
    \"issuer\": \"https://token.actions.githubusercontent.com\",
    \"subject\": \"$SUBJECT\",
    \"description\": \"GitHub Actions, branche main du depot $REPO\",
    \"audiences\": [\"api://AzureADTokenExchange\"]
  }" --output none
  echo "Identité fédérée « $CRED_NAME » créée (sujet : $SUBJECT)."
else
  echo "Identité fédérée « $CRED_NAME » déjà présente."
fi

RG_ID="/subscriptions/$SUB/resourceGroups/$AZ_RG"
ACR_ID=$(az acr show -n "$AZ_ACR" --query id -o tsv)
for pair in "Contributor|$RG_ID" "AcrPush|$ACR_ID"; do
  ROLE="${pair%%|*}"; SCOPE="${pair#*|}"
  if [ -z "$(az role assignment list --assignee-object-id "$SP_OID" --scope "$SCOPE" --role "$ROLE" --query "[0].id" -o tsv)" ]; then
    az role assignment create --assignee-object-id "$SP_OID" --assignee-principal-type ServicePrincipal \
      --role "$ROLE" --scope "$SCOPE" --output none
    echo "Rôle $ROLE attribué."
  fi
done

echo
echo "=== À copier dans GitHub : Settings > Secrets and variables > Actions > New repository secret ==="
echo "AZURE_CLIENT_ID       = $APP_ID"
echo "AZURE_TENANT_ID       = $TENANT"
echo "AZURE_SUBSCRIPTION_ID = $SUB"
echo "(Ce sont des identifiants, pas des mots de passe : sans l'identité fédérée, ils ne donnent aucun accès.)"
