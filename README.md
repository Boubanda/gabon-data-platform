# Gabon Data Platform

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
