-- =====================================================
-- 06_staging_portwatch.sql : nettoyage et contrôle des données RÉELLES
-- =====================================================
\timing on

DROP TABLE IF EXISTS staging.portwatch_daily;
DROP TABLE IF EXISTS staging.portwatch_daily_rejected;
DROP VIEW  IF EXISTS staging.portwatch_daily_checked;
DROP TABLE IF EXISTS staging.portwatch_ports;

-- Référentiel des ports, typé
CREATE TABLE staging.portwatch_ports AS
SELECT
    portid,
    TRIM(portname)                           AS port_name,
    NULLIF("LOCODE", '')                     AS locode,
    lat::numeric(9,6)                        AS latitude,
    lon::numeric(9,6)                        AS longitude,
    vessel_count_total::int                  AS nb_navires_observes,
    industry_top1                            AS industrie_principale,
    share_country_maritime_export::numeric   AS part_export_pays_pct,
    share_country_maritime_import::numeric   AS part_import_pays_pct
FROM raw.portwatch_ports;

-- Activité quotidienne : conversion + contrôles
CREATE VIEW staging.portwatch_daily_checked AS
WITH typed AS (
    SELECT
        CASE WHEN date ~ '^\d{4}-\d{2}-\d{2}$' THEN date::date END AS jour,
        portid,
        TRIM(portname) AS port_name,
        portcalls_container::numeric::int     AS escales_conteneurs,
        portcalls_dry_bulk::numeric::int      AS escales_vraquiers,
        portcalls_general_cargo::numeric::int AS escales_cargos,
        portcalls_roro::numeric::int          AS escales_rouliers,
        portcalls_tanker::numeric::int        AS escales_petroliers,
        portcalls_cargo::numeric::int         AS escales_marchandises,
        portcalls::numeric::int               AS escales_total,
        import_cargo::numeric  AS import_marchandises_t,
        import_tanker::numeric AS import_petroliers_t,
        import::numeric        AS import_total_t,
        export_cargo::numeric  AS export_marchandises_t,
        export_tanker::numeric AS export_petroliers_t,
        export::numeric        AS export_total_t,
        extracted_at,
        ingested_at
    FROM raw.portwatch_daily
),
numbered AS (
    SELECT *, ROW_NUMBER() OVER (PARTITION BY portid, jour ORDER BY ingested_at DESC) AS occurrence
    FROM typed
)
SELECT *,
    CASE
        WHEN jour IS NULL THEN 'date invalide'
        WHEN occurrence > 1 THEN 'doublon (port, jour)'
        WHEN LEAST(escales_total, escales_conteneurs, escales_vraquiers, escales_cargos,
                   escales_rouliers, escales_petroliers) < 0
             OR LEAST(import_total_t, export_total_t) < 0 THEN 'valeur négative'
        -- Cohérence : le total doit être la somme des détails
        WHEN escales_marchandises <> escales_conteneurs + escales_vraquiers
                                   + escales_cargos + escales_rouliers THEN 'escales marchandises incohérentes'
        WHEN escales_total <> escales_marchandises + escales_petroliers THEN 'escales totales incohérentes'
        -- Tolérance de 1 tonne : les totaux sont arrondis par la source
        WHEN ABS(import_total_t - import_marchandises_t - import_petroliers_t) > 1 THEN 'import incohérent'
        WHEN ABS(export_total_t - export_marchandises_t - export_petroliers_t) > 1 THEN 'export incohérent'
    END AS rejection_reason
FROM numbered;

CREATE TABLE staging.portwatch_daily AS
SELECT jour, portid, port_name,
       escales_total, escales_conteneurs, escales_vraquiers, escales_cargos,
       escales_rouliers, escales_petroliers,
       import_total_t, export_total_t,
       import_marchandises_t, import_petroliers_t,
       export_marchandises_t, export_petroliers_t,
       extracted_at
FROM staging.portwatch_daily_checked
WHERE rejection_reason IS NULL;

CREATE TABLE staging.portwatch_daily_rejected AS
SELECT * FROM staging.portwatch_daily_checked WHERE rejection_reason IS NOT NULL;

-- Index : accélère les requêtes par port et par date
CREATE INDEX ON staging.portwatch_daily (portid, jour);

SELECT 'valides' AS statut, COUNT(*) FROM staging.portwatch_daily
UNION ALL SELECT 'rejetées', COUNT(*) FROM staging.portwatch_daily_rejected;
