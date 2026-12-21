#!/usr/bin/env bash
# =====================================================
# Étape 5.3 : créer la base PostgreSQL managée dans Azure
# Lancement : docker compose run --rm --entrypoint bash az azure/02_create_postgres.sh
# Durée : 5 à 10 minutes
# =====================================================
set -euo pipefail
source azure/config.env

SECRETS=azure/secrets.env   # jamais envoyé sur GitHub (.gitignore)

# Nom du serveur : unique dans tout Azure. Mot de passe : généré aléatoirement,
# jamais affiché ni tapé à la main, gardé uniquement dans azure/secrets.env.
if [ ! -f "$SECRETS" ]; then
  SUFFIX=$(echo "$AZ_STORAGE" | tail -c 7)
  cat > "$SECRETS" <<CONF
AZ_PG_SERVER=pg-gabon-data-$SUFFIX
AZ_PG_ADMIN=gabonadmin
AZ_PG_PASSWORD=$(tr -dc 'A-Za-z0-9' </dev/urandom | head -c 28)
AZ_PG_DB=gabon_data
CONF
  echo "Identifiants générés dans $SECRETS"
fi
source "$SECRETS"

MY_IP=$(curl -s https://api.ipify.org)
echo "Serveur : $AZ_PG_SERVER | Région : $AZ_LOCATION | Ton adresse IP publique : $MY_IP"

echo "1/3 Création du serveur PostgreSQL 16 (taille la plus petite : Burstable B1ms, 32 Go)"
# Régions autorisées par l'abonnement, dans l'ordre de préférence.
# Si une région n'a plus de capacité (RegionalAllocationFailed), on essaie la suivante.
PG_REGIONS=(polandcentral spaincentral norwayeast belgiumcentral denmarkeast)

if az postgres flexible-server show -g "$AZ_RG" -n "$AZ_PG_SERVER" >/dev/null 2>&1; then
  CREATED=$(az postgres flexible-server show -g "$AZ_RG" -n "$AZ_PG_SERVER" --query location -o tsv \
            | tr -d ' ' | tr 'A-Z' 'a-z')
  echo "Le serveur existe déjà (région : $CREATED) : on le réutilise."
else
  CREATED=""
  for REGION in "${PG_REGIONS[@]}"; do
    echo "-> Tentative dans la région $REGION ..."
    if az postgres flexible-server create \
        --resource-group "$AZ_RG" --name "$AZ_PG_SERVER" --location "$REGION" \
        --version 16 --tier Burstable --sku-name Standard_B1ms --storage-size 32 \
        --admin-user "$AZ_PG_ADMIN" --admin-password "$AZ_PG_PASSWORD" \
        --public-access "$MY_IP" --zonal-resiliency Disabled \
        --tags projet=gabon-data-platform --yes --output none; then
      CREATED="$REGION"
      break
    fi
    echo "   Échec dans $REGION, on essaie la région suivante."
  done
  if [ -z "$CREATED" ]; then
    echo "Aucune région n'a de capacité disponible pour le moment. Réessaie plus tard."
    exit 1
  fi
  echo "Serveur créé dans la région : $CREATED"
fi

# On mémorise la région du serveur pour les étapes suivantes
grep -q '^AZ_PG_LOCATION=' azure/config.env \
  && sed -i "s/^AZ_PG_LOCATION=.*/AZ_PG_LOCATION=$CREATED/" azure/config.env \
  || echo "AZ_PG_LOCATION=$CREATED" >> azure/config.env

echo "2/3 Pare-feu : autoriser ton PC + les services Azure (pour le job planifié de l'étape 5)"
az postgres flexible-server firewall-rule create -g "$AZ_RG" -s "$AZ_PG_SERVER" \
  --name mon-pc --start-ip-address "$MY_IP" --end-ip-address "$MY_IP" --output none
az postgres flexible-server firewall-rule create -g "$AZ_RG" -s "$AZ_PG_SERVER" \
  --name services-azure --start-ip-address 0.0.0.0 --end-ip-address 0.0.0.0 --output none
az postgres flexible-server firewall-rule list -g "$AZ_RG" -s "$AZ_PG_SERVER" \
  --query "[].{regle:name, debut:startIpAddress, fin:endIpAddress}" --output table

echo "3/3 Base de données du projet"
if ! az postgres flexible-server db show -g "$AZ_RG" -s "$AZ_PG_SERVER" -n "$AZ_PG_DB" >/dev/null 2>&1; then
  az postgres flexible-server db create -g "$AZ_RG" -s "$AZ_PG_SERVER" -n "$AZ_PG_DB" --output none
fi

echo
echo "Serveur prêt : $AZ_PG_SERVER.postgres.database.azure.com (base : $AZ_PG_DB)"
