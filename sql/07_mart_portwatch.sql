-- =====================================================
-- 07_mart_portwatch.sql : indicateurs portuaires du Gabon (données réelles)
-- =====================================================
\timing on

DROP TABLE IF EXISTS mart.gabon_ports_annuel;

CREATE TABLE mart.gabon_ports_annuel AS
SELECT
    p.port_name                                   AS port,
    EXTRACT(YEAR FROM d.jour)::int                AS annee,
    COUNT(*)                                      AS jours_couverts,
    SUM(d.escales_total)                          AS escales,
    SUM(d.escales_petroliers)                     AS escales_petroliers,
    SUM(d.escales_conteneurs)                     AS escales_conteneurs,
    SUM(d.escales_vraquiers)                      AS escales_vraquiers,
    ROUND(SUM(d.import_total_t) / 1000)           AS import_kt,   -- milliers de tonnes
    ROUND(SUM(d.export_total_t) / 1000)           AS export_kt,
    ROUND(SUM(d.escales_total)::numeric / COUNT(*), 2) AS escales_par_jour,
    COUNT(*) < 365                                AS annee_incomplete
FROM staging.portwatch_daily d
JOIN staging.portwatch_ports p USING (portid)
GROUP BY p.port_name, EXTRACT(YEAR FROM d.jour);

-- Évolution d'Owendo, le premier port du pays
SELECT annee, escales, escales_par_jour, import_kt, export_kt, annee_incomplete
FROM mart.gabon_ports_annuel
WHERE port = 'Port Owendo'
ORDER BY annee;

-- Classement des ports en 2025 (dernière année complète)
SELECT port, escales, import_kt, export_kt
FROM mart.gabon_ports_annuel
WHERE annee = 2025
ORDER BY export_kt DESC;
