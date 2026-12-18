-- =====================================================
\timing on
-- 03_staging.sql : la couche nettoyée (staging)
-- 1. NETTOYER   ce qui peut être corrigé (espaces, majuscules)
-- 2. CONVERTIR  le texte en vrais types (date, nombre)
-- 3. CONTRÔLER  avec les règles de docs/regles_metier.md
-- 4. SÉPARER    lignes valides / lignes rejetées
-- =====================================================

DROP TABLE IF EXISTS staging.port_calls;
DROP TABLE IF EXISTS staging.port_calls_rejected;
DROP VIEW  IF EXISTS staging.port_calls_checked;

CREATE VIEW staging.port_calls_checked AS
WITH cleaned AS (
    -- Étapes 1 et 2 : nettoyage + conversion
    SELECT
        INITCAP(TRIM(port_name))    AS port_name,      -- 'owendo ' -> 'Owendo'
        TRIM(vessel_name)           AS vessel_name,
        INITCAP(TRIM(vessel_type))  AS vessel_type,    -- 'container' -> 'Container'

        -- On convertit seulement si le format est correct, sinon NULL
        CASE WHEN TRIM(arrival_date) ~ '^\d{4}-\d{2}-\d{2} \d{2}:\d{2}$'
             THEN TRIM(arrival_date)::timestamp END      AS arrival_date,
        CASE WHEN TRIM(departure_date) ~ '^\d{4}-\d{2}-\d{2} \d{2}:\d{2}$'
             THEN TRIM(departure_date)::timestamp END    AS departure_date,
        CASE WHEN TRIM(cargo_tons) ~ '^-?\d+(\.\d+)?$'
             THEN TRIM(cargo_tons)::numeric(12,2) END     AS cargo_tons,

        cargo_tons     AS cargo_tons_raw,      -- valeurs d'origine, gardées pour comprendre les rejets
        departure_date AS departure_date_raw,
        source_file,
        ingested_at
    FROM raw.port_calls
),
numbered AS (
    -- Repérer les doublons : même navire, même port, même arrivée
    SELECT *,
           ROW_NUMBER() OVER (
               PARTITION BY vessel_name, port_name, arrival_date
               ORDER BY ingested_at
           ) AS occurrence
    FROM cleaned
)
-- Étape 3 : contrôle des règles métier
SELECT *,
    CASE
        WHEN occurrence > 1                          THEN 'doublon'
        WHEN arrival_date IS NULL                    THEN 'date d''arrivée invalide'
        WHEN departure_date IS NULL
             AND NULLIF(TRIM(departure_date_raw), '') IS NOT NULL
                                                     THEN 'date de départ invalide'
        WHEN cargo_tons IS NULL
             AND cargo_tons_raw IS NOT NULL          THEN 'tonnage non numérique'
        WHEN cargo_tons < 0                          THEN 'tonnage négatif'
        WHEN departure_date IS NOT NULL
             AND departure_date <= arrival_date      THEN 'départ avant arrivée'
    END AS rejection_reason,
    CASE
        WHEN vessel_type IS NULL THEN 'type de navire inconnu'
    END AS warning
FROM numbered;

-- Étape 4a : les lignes valides
CREATE TABLE staging.port_calls AS
SELECT port_name, vessel_name, vessel_type,
       arrival_date, departure_date, cargo_tons,
       warning, source_file, ingested_at
FROM staging.port_calls_checked
WHERE rejection_reason IS NULL;

-- Étape 4b : les lignes rejetées (mises de côté, jamais supprimées)
CREATE TABLE staging.port_calls_rejected AS
SELECT port_name, vessel_name, arrival_date, departure_date,
       cargo_tons_raw, rejection_reason, source_file, ingested_at
FROM staging.port_calls_checked
WHERE rejection_reason IS NOT NULL;

-- Vérification
SELECT 'valides'  AS statut, COUNT(*) FROM staging.port_calls
UNION ALL
SELECT 'rejetées', COUNT(*) FROM staging.port_calls_rejected;

SELECT port_name, vessel_name, vessel_type, arrival_date, cargo_tons, warning
FROM staging.port_calls
ORDER BY arrival_date;

SELECT vessel_name, cargo_tons_raw, rejection_reason
FROM staging.port_calls_rejected
ORDER BY arrival_date;
