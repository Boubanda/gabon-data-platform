#!/usr/bin/env bash
# Met le nombre de nouvelles tentatives du job à 0.
# Pourquoi ce script : « az containerapp job update --replica-retry-limit 0 » ignore la valeur 0
# (elle est traitée comme « non renseignée »). On passe donc directement par l'API REST d'Azure
# avec un PATCH, qui ne modifie QUE ce champ (les secrets et le reste de la configuration sont conservés).
set -euo pipefail
source azure/config.env
SUB=$(az account show --query id -o tsv)
URL="https://management.azure.com/subscriptions/$SUB/resourceGroups/$AZ_RG/providers/Microsoft.App/jobs/$AZ_JOB?api-version=2024-03-01"

az rest --method patch --url "$URL" \
  --body '{"properties":{"configuration":{"replicaRetryLimit":0}}}' --output none
echo "PATCH envoyé. Configuration actuelle :"
az rest --method get --url "$URL" \
  --query "{retry:properties.configuration.replicaRetryLimit, timeout:properties.configuration.replicaTimeout, cron:properties.configuration.scheduleTriggerConfig.cronExpression, etat:properties.provisioningState}" -o table
