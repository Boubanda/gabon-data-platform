#!/usr/bin/env bash
# =====================================================
# Étape 5.0 : activer les « fournisseurs de ressources » Azure du projet (une seule fois)
# Un abonnement neuf n'a pas tous les services activés : il faut les enregistrer.
# Lancement : docker compose run --rm --entrypoint bash az azure/00_register_providers.sh
# =====================================================
set -euo pipefail

PROVIDERS=(
  Microsoft.Storage              # Data Lake (déjà activé automatiquement)
  Microsoft.DBforPostgreSQL      # Base PostgreSQL managée
  Microsoft.ContainerRegistry    # Registre d'images Docker
  Microsoft.App                  # Container Apps (job planifié)
  Microsoft.OperationalInsights  # Journaux (logs) des Container Apps
)

for p in "${PROVIDERS[@]}"; do
  echo "Enregistrement de $p ..."
  az provider register --namespace "$p" --wait
done

echo
az provider list --query "[?contains('${PROVIDERS[*]}', namespace)].{fournisseur:namespace, etat:registrationState}" --output table
