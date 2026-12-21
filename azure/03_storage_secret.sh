#!/usr/bin/env bash
# Récupère la chaîne de connexion du Data Lake et la range dans azure/secrets.env (jamais sur GitHub)
# Lancement : docker compose run --rm --entrypoint bash az azure/03_storage_secret.sh
set -euo pipefail
source azure/config.env
CS=$(az storage account show-connection-string -g "$AZ_RG" -n "$AZ_STORAGE" -o tsv)
sed -i '/^AZ_STORAGE_CONNECTION_STRING=/d' azure/secrets.env
# Guillemets simples obligatoires : la chaîne contient des « ; » que bash prendrait pour des fins de commande.
echo "AZ_STORAGE_CONNECTION_STRING='$CS'" >> azure/secrets.env
echo "Chaîne de connexion du Data Lake ajoutée à azure/secrets.env"
