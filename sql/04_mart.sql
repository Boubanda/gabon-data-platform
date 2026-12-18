-- =====================================================
\timing on
-- 04_mart.sql : la couche analytique (mart)
-- Données prêtes à être affichées dans un tableau de bord.
-- On part UNIQUEMENT de staging (données fiables).
-- =====================================================

DROP TABLE IF EXISTS mart.port_activity;
DROP TABLE IF EXISTS mart.data_quality;

-- 1. Activité par port : la table qu'un directeur de port consulterait
CREATE TABLE mart.port_activity AS
SELECT
    port_name,
    COUNT(*)                                     AS nb_escales,
    COUNT(DISTINCT vessel_name)                  AS nb_navires,
    SUM(cargo_tons)                              AS tonnage_total,
    ROUND(AVG(cargo_tons), 0)                    AS tonnage_moyen,
    ROUND(AVG(EXTRACT(EPOCH FROM (departure_date - arrival_date)) / 3600)::numeric, 1)
                                                 AS duree_moyenne_heures
FROM staging.port_calls
GROUP BY port_name;

-- 2. Qualité des données : le rapport du Data Engineer
CREATE TABLE mart.data_quality AS
SELECT
    (SELECT COUNT(*) FROM raw.port_calls)                 AS lignes_recues,
    (SELECT COUNT(*) FROM staging.port_calls)             AS lignes_valides,
    (SELECT COUNT(*) FROM staging.port_calls_rejected)    AS lignes_rejetees,
    ROUND(100.0 * (SELECT COUNT(*) FROM staging.port_calls)
          / NULLIF((SELECT COUNT(*) FROM raw.port_calls), 0), 1) AS taux_qualite_pct;

-- Vérification
SELECT * FROM mart.port_activity ORDER BY tonnage_total DESC;
SELECT * FROM mart.data_quality;
