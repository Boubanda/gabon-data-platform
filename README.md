# Gabon Data Platform

[![CI](https://github.com/Boubanda/gabon-data-platform/actions/workflows/ci.yml/badge.svg)](https://github.com/Boubanda/gabon-data-platform/actions/workflows/ci.yml) [![Déploiement](https://github.com/Boubanda/gabon-data-platform/actions/workflows/deploy.yml/badge.svg)](https://github.com/Boubanda/gabon-data-platform/actions/workflows/deploy.yml)

Plateforme Data Engineering d'apprentissage : collecte, stockage, transformation et exploitation de données portuaires et logistiques (données synthétiques puis publiques).

## Stack (module 1)
- PostgreSQL 16 (Docker Compose, port local 5433)
- Architecture en couches : `raw` → `staging` → `mart`

## Démarrage
```powershell
copy .env.example .env   # puis changer le mot de passe
docker compose up -d
docker compose ps
docker exec -it de-postgres psql -U de_user -d gabon_data
```

## Structure
```
sql/      scripts SQL (schémas, données, analyses, contrôles qualité)
scripts/  scripts Python (pipelines, à partir du module 2)
docs/     architecture et notes
data/     fichiers locaux (non versionnés)
```

## Pipeline (module 1)

```
raw.port_calls  ──►  staging.port_calls           ──►  mart.port_activity
 (brut, TEXT)        staging.port_calls_rejected       mart.data_quality
```

| Étape | Fichier | Rôle |
|---|---|---|
| 1 | `sql/01_schemas.sql` | Crée les couches `raw`, `staging`, `mart` |
| 2 | `sql/02_raw.sql` | Charge les données brutes (avec traçabilité) |
| 3 | `sql/03_staging.sql` | Nettoie, convertit, contrôle, sépare valides / rejetées |
| 4 | `sql/04_mart.sql` | Indicateurs par port + rapport de qualité |

Règles de qualité : voir [`docs/regles_metier.md`](docs/regles_metier.md).

```powershell
foreach ($f in "01_schemas","02_raw","03_staging","04_mart") {
  docker exec de-postgres psql -U de_user -d gabon_data -P pager=off -f /sql/$f.sql
}
```

### Résultat sur les données de test
- 8 lignes reçues, 4 valides, 4 rejetées (taux de qualité : 50 %)
- Owendo : 3 escales, 29 500 t, durée moyenne 24 h
- Port-Gentil : 1 escale, 15 000 t, durée 33 h

## Données réelles : IMF PortWatch (module 2)

Source : [IMF PortWatch](https://portwatch.imf.org) (FMI + Université d'Oxford), escales et volumes estimés
à partir de données AIS satellite (UN Global Platform). Réutilisation avec attribution au FMI.

| Étape | Fichier | Rôle |
|---|---|---|
| Ingestion API | `scripts/ingest_portwatch.py` | Pagination (5 000 lignes/appel), réessais, incrémental `--since`, monde entier `--country ALL` |
| raw | `sql/05_raw_portwatch.sql` | Chargement `COPY` des 6 ports gabonais, 17 412 jours |
| staging | `sql/06_staging_portwatch.sql` | Typage, contrôles de cohérence (tolérance d'arrondi 1 t), index |
| mart | `sql/07_mart_portwatch.sql` | Indicateurs annuels par port |

```powershell
python scripts/ingest_portwatch.py
foreach ($f in "05_raw_portwatch","06_staging_portwatch","07_mart_portwatch") {
  docker exec de-postgres psql -U de_user -d gabon_data -P pager=off -f /sql/$f.sql
}
```

### Premiers résultats (Port Owendo)
- 2020 : -20 % d'escales et -33 % d'imports par rapport à 2019
- 2025 : 571 escales, record de la période ; 2026 (au 11/12) : 1,62 escale/jour, rythme le plus élevé
- Les terminaux pétroliers offshore concentrent l'essentiel du tonnage exporté avec peu d'escales

### Limites connues
- Seuls les navires de commerce détectés par AIS sont comptés ; les escales de soutage sont exclues.
- Les volumes sont des **estimations** (modèle FMI), pas des statistiques douanières.

## Orchestration : Apache Airflow (module 3)

Le DAG `dags/gabon_portwatch_daily.py` exécute tout le pipeline **chaque jour à 6h00 UTC** :

```
ingest → load_raw → check_raw → dbt_build
```

- 2 réessais automatiques (5 min d'intervalle) par tâche
- `check_raw` bloque la transformation si : < 15 000 lignes ou données de plus de 14 jours
- `dbt_build` construit le modèle en étoile et exécute les 17 tests dbt (échec = pipeline rouge)
- Image Airflow personnalisée (`airflow.Dockerfile`) : dbt installé dans un environnement Python isolé
- Chargement **idempotent** (`CREATE TABLE IF NOT EXISTS` + `TRUNCATE` + `COPY`) : relançable sans effet de bord

```powershell
docker exec de-postgres psql -U de_user -d gabon_data -c "CREATE DATABASE airflow;"   # une seule fois
docker compose up -d
# interface : http://localhost:8080
```

### Incident résolu (18/12/2026)
`load_raw` échouait au 2e passage : `DROP TABLE raw.portwatch_daily` impossible car la vue
`staging.portwatch_daily_checked` en dépend. Correction : ne plus supprimer la table raw,
mais la vider (`TRUNCATE`) et la recharger.

`dbt_build` échouait au 1er essai : `PermissionError` sur `dbt_gabon/target/manifest.json`, fichier créé
par le conteneur dbt manuel (utilisateur root) puis réécrit par Airflow (utilisateur airflow).
Correction : dossiers de travail séparés pour Airflow (`--target-path /tmp/dbt_target --log-path /tmp/dbt_logs`).
Le réessai automatique a ensuite réussi sans intervention.

## Transformation : dbt (module 4)

Modèle en étoile construit par dbt (`dbt_gabon/`), schémas `dbt_staging` et `dbt_marts` :

```
raw.portwatch_daily ─► stg_portwatch__daily ─┬─► dim_date ──────┐
                                             └─► fct_port_daily ─┼─► agg_port_annuel
raw.portwatch_ports ─► stg_portwatch__ports ───► dim_port ───────┘
```

- 6 modèles, 17 tests (unicité, non-nullité, clés étrangères, cohérence des escales et tonnages)
- `dbt build` construit les modèles **et** les teste : un test en échec bloque les modèles en aval
- dbt tourne dans Docker (image figée `gabon-dbt:1.12.8`) : environnement reproductible

```powershell
docker compose build dbt
docker compose run --rm dbt build --profiles-dir .
docker compose run --rm dbt docs generate --profiles-dir .
docker compose run --rm --service-ports dbt docs serve --profiles-dir . --host 0.0.0.0 --port 8081
```

## Cloud : Microsoft Azure (module 5)

Le pipeline tourne seul dans Azure, chaque nuit à 02h17 UTC, sans le PC.

```
API PortWatch ──► Data Lake ADLS Gen2 (raw/portwatch/ingestion_date=AAAA-MM-JJ/)
      │                    │  (repli si l'API est indisponible)
      ▼                    ▼
  Job Azure Container Apps (image gabon-pipeline, registre ACR)
      ▼
  PostgreSQL Flexible Server (B1ms) ──► dbt build (target azure, 23 tests)
```

| Ressource | Nom | Rôle |
|---|---|---|
| Groupe de ressources | rg-gabon-data | contient tout |
| Data Lake (ADLS Gen2) | stgabondatadzws9y | archive brute, partitionnée par date d'ingestion |
| PostgreSQL Flexible Server | pg-gabon-data-dzws9y | entrepôt (raw, dbt_staging, dbt_marts) |
| Container Registry (Basic) | acrgabondzws9y | stocke l'image du pipeline |
| Container Apps Job | job-gabon-pipeline | exécution planifiée (cron `17 2 * * *`) |
| Identité gérée | id-gabon-pipeline | droit AcrPull sur le registre |

Scripts (lancés via le service `az`, l'Azure CLI dans Docker) :

```powershell
docker compose run --rm --entrypoint bash az azure/00_register_providers.sh
docker compose run --rm --entrypoint bash az azure/01_create_data_lake.sh
docker compose run --rm --entrypoint bash az azure/02_create_postgres.sh
docker compose run --rm --entrypoint bash az azure/03_storage_secret.sh
# image construite sur le PC (az acr build est bloqué sur Azure for Students)
docker build --provenance=false --sbom=false -f pipeline.Dockerfile -t acrgabondzws9y.azurecr.io/gabon-pipeline:1.3 .
docker push acrgabondzws9y.azurecr.io/gabon-pipeline:1.3
docker compose run --rm -e IMAGE_TAG=gabon-pipeline:1.3 --entrypoint bash az azure/04_deploy_job.sh
# diagnostic
docker compose run --rm --entrypoint bash az azure/diag_job_logs.sh <execution>
docker compose run --rm --entrypoint bash az azure/diag_secret.sh
```

Les secrets sont dans `azure/secrets.env` (ignoré par git et par Docker), jamais dans le code ni dans l'image.

**Résilience :** si l'API PortWatch est saturée (erreur 429, quota partagé côté serveur), le script réessaie 8 fois en respectant le délai `Retry after` imposé par le service. En cas d'échec, il recharge la dernière ingestion du Data Lake, reconstruit l'entrepôt (PASS=23), puis se termine en `Failed` avec le message « SUR LES DONNÉES PRÉCÉDENTES » pour signaler la panne de la source.

**Coûts :** crédit Azure for Students de 91 €, sans carte bancaire. Environ 20 €/mois après le passage du registre en Basic. Un budget `budget-gabon-data` (25 $/mois, alertes à 80 % réel et 100 % prévu) envoie un e-mail si la consommation s'emballe.

### Incidents résolus (module 5)

- **Région refusée** (politique Azure for Students) : déploiement en polandcentral.
- **MissingSubscriptionRegistration** : enregistrement des fournisseurs de ressources (script 00).
- **`az acr build` interdit** (TasksOperationsNotAllowed) : image construite sur le PC puis envoyée au registre.
- **Environnement « Express »** créé par défaut, incompatible avec les jobs : recréé en `ConsumptionOnly`.
- **UNAUTHORIZED au téléchargement de l'image** : l'image Docker Desktop était un manifest list avec attestations. Corrigé avec `--provenance=false --sbom=false`.
- **Erreur 429 de l'API** : respect du `Retry after`, et repli sur le Data Lake.
- **Secret de stockage tronqué à 30 caractères** : `source` coupait la chaîne de connexion à chaque `;`. La valeur est maintenant entre guillemets simples, et les secrets sont rafraîchis à chaque déploiement (vérification avec `diag_secret.sh`).
- **Double exécution en mode repli** : `replica-retry-limit 0`, puisque le script gère déjà ses propres essais.

## Plateforme maritime : Global Fishing Watch (phase 2)

Deuxième source de données, au niveau de **chaque navire** : les événements AIS calculés par
[Global Fishing Watch](https://globalfishingwatch.org) (API Events v3, accès gratuit non commercial).

> Données : © Global Fishing Watch. Les événements (escales, coupures AIS, rencontres, stationnements)
> sont des estimations algorithmiques « apparentes » : ce sont des signaux à investiguer, pas des preuves.

Pourquoi pas aisstream.io (flux AIS temps réel prévu au départ) : le service n'accepte plus de comptes
et s'arrête le 31/12/2026. GFW a environ 72 h de retard, mais fournit des événements déjà calculés.

| Couche | Objet | Contenu |
|---|---|---|
| raw | `raw.gfw_events` | 1 ligne par événement, JSON complet dans `payload` (approche ELT), ~13 000 événements / an |
| seed | `gfw_ports_gabon` | référentiel versionné : identifiant de port GFW -> zone portuaire, type de site |
| staging | `stg_gfw__events`, `stg_gfw__port_visits` | champs extraits du JSON, drapeau `in_zee_gabon` (code ZEE 8476) |
| marts | `dim_vessel` | ~990 navires : nom, MMSI, pavillon, catégorie |
| marts | `fct_gfw_port_visit` | ~7 000 escales dans les ports gabonais, drapeau `sejour_long` (> 30 jours) |
| marts | `fct_maritime_alert` | coupures AIS (balises exclues), rencontres en mer, stationnements > 24 h loin des ports |
| marts | `agg_gfw_port_mensuel` | trafic mensuel par zone portuaire et catégorie de navire |

Tests : 54 au total (PortWatch + GFW), dont « aucune escale d'un port étranger », dates cohérentes,
relations navires/ports, et un **avertissement** si un nouveau port gabonais apparaît hors du référentiel.

Premiers résultats (12 mois) : Port-Gentil 3 475 escales (60 % de navires offshore, capitale pétrolière),
Libreville-Owendo 1 723 (port de commerce, 694 escales de cargos, cohérent avec PortWatch),
229 alertes dans la ZEE (23 coupures AIS, 16 rencontres entre navires de pêche, 190 stationnements).

Le jeton GFW est un secret (`GFW_TOKEN` dans `azure/secrets.env`, secret `gfw-token` du job Azure).

```powershell
# test de couverture (exploration)
docker run --rm --env-file azure/secrets.env -v "${PWD}:/app" -w /app python:3.12-slim python scripts/gfw_coverage_test.py
# ingestion seule
docker run --rm --env-file azure/secrets.env -v "${PWD}:/app" -w /app python:3.12-slim python scripts/ingest_gfw.py
```

Dans Azure, `pipeline/run_pipeline.sh` ingère les deux sources avec un **repli par source** :
si PortWatch est saturé, GFW reste à jour (et inversement), et le job signale la source en échec.

### Incidents résolus (phase 2)

- **aisstream.io fermé** : bascule sur Global Fishing Watch.
- **HTTP 403, erreur Cloudflare 1010** : l'agent par défaut « Python-urllib » est bloqué ; en-tête `User-Agent` explicite.
- **Noms de ports différents de PortWatch** (« LIBREVILLE » est un mouillage du port `gab-owendo`) : jointure sur l'identifiant de port GFW et référentiel en seed.
- **Zone rectangulaire débordant sur les pays voisins** : filtre sur le pays du port et sur le code ZEE 8476.
- **`--replica-retry-limit 0` ignoré par la CLI Azure** (0 traité comme vide) : PATCH direct sur l'API REST (`azure/05_set_retry_limit.sh`).

## Tableau de bord : Gabon Maritime Intelligence (phase 3)

Application **Streamlit** (`dashboard/`) qui lit directement les tables dbt.

```powershell
docker compose up -d --build dashboard   # puis http://localhost:8501
```

- **Indicateurs des 30 derniers jours** (escales, navires, durée d'escale, alertes, coupures AIS), avec l'évolution par rapport aux 30 jours précédents.
- **Carte maritime** (Folium) : contour officiel du Gabon (geoBoundaries, CC BY 4.0), fonds clair, satellite ou sombre (Esri), balisage OpenSeaMap, ports regroupés par zone avec étiquettes, alertes cliquables, densité d'activité, liaisons entre ports.
- **Trafic portuaire** (Plotly) : escales mensuelles par zone (mois complets uniquement), composition par catégorie de navire, pavillons, tableau des ports.
- **Alertes** : histogramme mensuel, navires les plus signalés, journal exportable en CSV.
- **Fiche navire** : recherche par nom, pavillon ou MMSI, carte du parcours, chronologie des escales et des alertes.

Choix de conception : thème sombre maritime, page déclarée en français (traduction automatique du navigateur
désactivée), fonds de carte sans clé API, mention des sources en pied de page.

### En ligne (Azure Container Apps)

👉 **https://app-gabon-dashboard.bravebeach-54da8fc8.polandcentral.azurecontainerapps.io**
(premier chargement : 10 à 30 s, l'application s'éteint quand personne ne l'utilise)

- Application `app-gabon-dashboard` dans le même environnement que le job, image `gabon-dashboard` dans le registre.
- `min-replicas 0` : aucun coût hors utilisation (part gratuite de Container Apps).
- **Moindre privilège** : l'application se connecte avec le compte PostgreSQL `dashboard_reader`,
  en **lecture seule** sur `dbt_marts`, `dbt_referentiel` et `dbt_staging`, y compris sur les tables que dbt
  recrée chaque nuit (`ALTER DEFAULT PRIVILEGES`). Le script vérifie que l'écriture est refusée.

```powershell
docker run --rm -v "${PWD}:/w" -w /w postgres:16 bash azure/06_create_dashboard_reader.sh
docker build --provenance=false --sbom=false -t acrgabondzws9y.azurecr.io/gabon-dashboard:0.3 dashboard
docker push acrgabondzws9y.azurecr.io/gabon-dashboard:0.3
docker compose run --rm -e IMAGE_TAG=gabon-dashboard:0.3 --entrypoint bash az azure/07_deploy_dashboard.sh
```

Incident : le site affichait « Columns not found: latitude, longitude » car le modèle dbt avait évolué
sans que l'image du job planifié soit redéployée. Corrigé (dbt build sur Azure + image pipeline 1.5).
Leçon : tout changement de modèle doit être suivi du redéploiement de ce qui l'exécute (prochaine étape : CI/CD).

## Score de risque par navire (étape 2)

Modèle `fct_vessel_risk` : un score de **0 à 100** par navire dans la ZEE du Gabon, calculé par des règles
**transparentes** (chaque point est justifié dans la colonne `motifs`). C'est un outil de **priorisation**
pour un agent de surveillance, pas une preuve d'infraction.

| Composante | Règle | Max |
|---|---|---|
| Coupures AIS volontaires | 10 pts la 1re, +5 par coupure suivante (max 30), +1 pt par 24 h cumulées (max 10) | 40 |
| Rencontres en mer | 20 pts avec un transporteur frigorifique (transbordement possible), 5 pts entre navires de pêche (pêche en bœuf probable), max 30 ; +10 si pêche sans autorisation publique correspondante | 40 |
| Stationnements inhabituels | 5 pts par stationnement > 24 h hors des zones offshore habituelles | 15 |
| Pavillon | 10 pts si inconnu, 5 si pavillon de complaisance (liste ITF, seed `pavillons_complaisance`) | 10 |
| Identité | 5 pts si le navire n'a pas de nom | 5 |

- **Zones offshore habituelles déduites des données** : cellules de 0,1° (~11 km) où au moins 5 navires de
  service différents stationnent (desserte des plateformes). Y stationner ne compte pas.
- Niveaux : faible < 15 ≤ modéré < 35 ≤ élevé < 60 ≤ critique.
- Résultat sur 12 mois : 937 navires, **6 « élevé »**, 20 « modéré », 911 « faible » : un agent peut se concentrer sur 26 navires.

**Itération (v1 -> v2)**, après examen du classement :
- les plafonds saturaient dès 2 événements (7 coupures = 2 coupures) : barème progressif et prise en compte de la durée ;
- les rencontres entre chalutiers d'une même flotte (numéros consécutifs) relèvent probablement de la
  **pêche en bœuf**, une technique normale : elles comptent désormais beaucoup moins que les rencontres avec
  un transporteur frigorifique (transbordement possible).

Tests : score borné 0-100, plafonds de chaque composante, niveaux valides, unicité, relation avec `dim_vessel`.
Le tableau de bord a un onglet **🎯 Risque navires** et affiche le score dans chaque fiche navire.

## Radar satellite : navires sans AIS (« navires fantômes »)

L'AIS est déclaratif : un navire peut l'éteindre. Le radar Sentinel-1 voit les coques de jour comme de nuit,
à travers les nuages. Global Fishing Watch croise chaque détection radar avec les positions AIS du même moment.

| Étape | Détail |
|---|---|
| Ingestion | `scripts/ingest_gfw.py` : API 4Wings, `public-global-sar-presence`, détections avec et sans AIS, 12 mois, ZEE officielle du Gabon (région 8476) |
| Plateformes | `scripts/ingest_gfw_infra.py` : API Bulk Download, `public-fixed-infrastructure-data` (Paolo et al.), structures fixes Sentinel-1/2, regroupées par structure (≈ 200 plateformes pétrolières) |
| dbt | `stg_gfw__sar`, `stg_gfw__infra`, `cote_gabon` (seed, trait de côte), `dim_plateforme_offshore`, `fct_sar_detection`, `agg_sar_mensuel` |
| Tableau de bord | onglet 🛰️ Radar, couches « Navires fantômes » et « Plateformes offshore » sur la carte |
| Alertes | nouvelles détections « En mer » dans l'e-mail quotidien |

**Tri des détections sans AIS** (`fct_sar_detection`), de la plus probable à la plus suspecte :

| Catégorie | Règle | Interprétation |
|---|---|---|
| Zone portuaire | < 15 km d'un port | pirogues, barges, remorqueurs |
| Bande côtière | < 20 km de la côte | pêche artisanale, non soumise à l'AIS |
| Objet fixe probable | même endroit (~2 km) au moins 10 jours | barge amarrée, épave, structure |
| Zone offshore | < 10 km d'une plateforme | navires de service pétrolier |
| **En mer** | tout le reste | **navire « fantôme » potentiel, priorité haute** |

Deux détections sans AIS à moins de ~2 km le même jour comptent pour un seul objet. Les seuils sont des
variables dbt (`sar_km_port`, `sar_km_cote`, `sar_km_plateforme`).

**Indicateurs** : détections « En mer » au dernier passage et en cumul sur la période, et **taux d'opacité au
large** (part des détections sans AIS hors ports et bande côtière). Le satellite passe tous les 2 à 3 jours :
le cumul additionne toutes les images, un même navire peut y compter plusieurs fois.

**Limites** : un navire sans AIS n'est pas forcément illégal (petits navires non équipés) ; c'est un signal à
recouper. Les détections radar arrivent avec ~5 jours de décalage, les plateformes avec ~3 mois.
Sources : © Global Fishing Watch, données Copernicus Sentinel-1/2.

## Pêche dans les aires marines protégées

Le Gabon a créé en 2017 un réseau de 20 aires protégées aquatiques (décret n°00161/PR du 1er juin 2017) :
**9 parcs marins**, où la pêche industrielle et artisanale est interdite, et **11 réserves aquatiques**, où elle est
encadrée. Chaque événement Global Fishing Watch indique les aires (identifiants WDPA) qu'il traverse.

| Étape | Détail |
|---|---|
| Ingestion | `ingest_gfw.py` récupère aussi `public-global-fishing-events` (pêche apparente des navires de pêche AIS) |
| Référentiel | seed `aires_marines_protegees` : nom, type, pays et **régime de pêche** (Interdite / Réglementée / Hors Gabon). La base mondiale WDPA ne renseigne pas les zones de non-prélèvement du Gabon : le régime vient du décret. `scripts/ingest_gfw_mpa.py` liste les aires traversées par les événements (pour compléter le seed). |
| dbt | `fct_peche_aire_protegee` (un épisode de pêche × une aire) ; nouvelle alerte `peche_zone_interdite` dans `fct_maritime_alert` |
| Score de risque | + 15 pts au 1er épisode de pêche en zone interdite, + 1 par épisode suivant (max 25) |
| Tableau de bord | alertes « Pêche en zone interdite » sur la carte, section « Pêche dans les aires marines protégées » dans l'onglet Alertes |
| Alertes | nouveaux épisodes dans l'e-mail quotidien (l'historique est enregistré comme point de départ) |

**Limites** : la pêche GFW est « apparente » (estimée à partir de la vitesse et de la trajectoire AIS) ; un
épisode long peut ne traverser qu'une partie d'une aire ; seuls les navires équipés d'AIS sont vus. Le Parc marin
de l'île Mbanié est classé « Hors Gabon » depuis l'arrêt de la Cour internationale de Justice du 19 mai 2025.

## Identité des navires

GFW crée un nouvel identifiant quand un navire change de nom ou cesse d'émettre son nom : un même navire peut
apparaître sous plusieurs identifiants (53 MMSI partagés sur 989 identifiants au Gabon), et ses signaux se
retrouvent dispersés entre plusieurs fiches.

| Étape | Détail |
|---|---|
| Ingestion | `scripts/ingest_gfw_identity.py` : API Vessels (`public-global-vessel-identity`), lots de 50 identifiants regroupés par MMSI (l'API ne regroupe que les identifiants d'une même requête) |
| dbt | `stg_gfw__identity`, `dim_navire_identite` : chaque identifiant -> navire réel (`navire_id`) et identité principale |
| Regroupement | 1. regroupement GFW (API) ; 2. même MMSI valide sans jamais deux noms différents (« NOM » + « sans nom », « GUO JI 839 » / « GUOJI839 »). Un MMSI émis sous deux noms n'est pas regroupé : il est signalé |
| Score de risque v3 | calculé par **navire réel** ; identité : 5 pts sans nom, 5 pts navire de pêche sans aucune autorisation publique connue, 5 pts MMSI émis sous plusieurs noms (max 15) |
| Tableau de bord | fiche navire : identités regroupées, IMO, indicatif, engin, registres, autorisations, liste INN |

**Limites** : une autorisation absente des registres publics (ORGP, registres nationaux suivis par GFW) n'est pas
une absence d'autorisation : un accord de pêche national peut ne pas être publié.

## CI/CD : GitHub Actions

Chaque `git push` déclenche toute la chaîne, sans commande manuelle :

```
git push ──► CI (≈ 45 s)                         ──► Déploiement (≈ 3 min, si la CI réussit sur main)
             PostgreSQL jetable                       connexion Azure par OIDC (sans mot de passe)
             échantillon ci/fixtures/ -> raw          images pipeline + tableau de bord (tag = commit)
             dbt build : modèles + 48 tests           mise à jour du job planifié et du site
             compilation du code Python               exécution immédiate du pipeline (tables à jour)
```

- `.github/workflows/ci.yml` : intégration continue sur chaque push et pull request (ignorée pour la seule documentation).
- `.github/workflows/deploy.yml` : déploiement continu après une CI réussie sur `main` ; bouton « Run workflow » pour redéployer à la main.
- `ci/make_fixtures.py` : régénère l'échantillon de test (~1 Mo) ; `ci/load_fixtures.py` le charge avec la fonction de production.
- `azure/08_github_oidc.sh` : application Entra ID + identité fédérée (dépôt et branche `main` uniquement) +
  droits limités au groupe de ressources (Contributor) et au registre (AcrPush). Les secrets de l'application restent dans Azure.

### Incidents résolus (CI/CD)

- **`invalid_tenant` (AADSTS90002)** : un nom de secret avait été collé à la place de sa valeur.
- **`AADSTS700213`** : GitHub émet le sujet OIDC avec les identifiants numériques immuables du compte et du dépôt
  (`repo:Boubanda@<id>/gabon-data-platform@<id>:ref:refs/heads/main`) ; identité fédérée créée avec ce sujet exact.
- **`oauth2/token : EOF` à l'envoi d'une image** : coupure réseau passagère GitHub -> Azure ; envois réessayés 4 fois avec reconnexion.
