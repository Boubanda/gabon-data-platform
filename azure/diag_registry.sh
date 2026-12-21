#!/usr/bin/env bash
# Diagnostic : pourquoi le job ne peut-il pas lire l'image dans le registre ?
source azure/config.env
echo "--- Registre ---"
az acr show -n "$AZ_ACR" --query "{admin:adminUserEnabled, public:publicNetworkAccess, anonyme:anonymousPullEnabled, authArm:policies.azureAdAuthenticationAsArmPolicy.status, sku:sku.name}" -o table
echo "--- Images et tags ---"
az acr repository list -n "$AZ_ACR" -o tsv
az acr repository show-tags -n "$AZ_ACR" --repository gabon-pipeline -o tsv
echo "--- Manifeste du tag 1.0 ---"
az acr manifest show-metadata -r "$AZ_ACR" -n gabon-pipeline:1.0 --query "{digest:digest, type:mediaType, taille:imageSize}" -o table 2>&1 | tail -4
echo "--- Accès au registre configuré dans le job ---"
az containerapp job show -n "$AZ_JOB" -g "$AZ_RG" --query "properties.configuration.registries" -o json
echo "--- Image configurée dans le job ---"
az containerapp job show -n "$AZ_JOB" -g "$AZ_RG" --query "properties.template.containers[0].image" -o tsv
