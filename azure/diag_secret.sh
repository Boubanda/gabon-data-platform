#!/usr/bin/env bash
# Vérifie les secrets du job SANS jamais afficher leur valeur (longueur et forme seulement).
set -euo pipefail
source azure/config.env
source azure/secrets.env
az config set extension.use_dynamic_install=yes_without_prompt --only-show-errors >/dev/null
check() {
  local nom="$1" attendu="$2"
  local v
  v=$(az containerapp job secret show -n "$AZ_JOB" -g "$AZ_RG" --secret-name "$nom" --query value -o tsv 2>/dev/null || echo "")
  if [ -z "$v" ]; then echo "$nom : ABSENT ou vide"; return; fi
  echo "$nom : longueur dans Azure = ${#v}, longueur attendue = ${#attendu}, identique = $([ "$v" = "$attendu" ] && echo oui || echo NON)"
  case "$v" in *AccountName=*) echo "   contient AccountName : oui";; *) if [ "$nom" = storage-cs ]; then echo "   contient AccountName : NON"; fi;; esac
}
check pg-password "$AZ_PG_PASSWORD"
check storage-cs "$AZ_STORAGE_CONNECTION_STRING"
check gfw-token "${GFW_TOKEN:-}"
