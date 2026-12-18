-- =====================================================
-- 01_schemas.sql : architecture en couches
-- raw     : données brutes, telles que reçues de la source
-- staging : données nettoyées et typées
-- mart    : données prêtes pour l'analyse (tableaux de bord)
-- =====================================================

CREATE SCHEMA IF NOT EXISTS raw;
CREATE SCHEMA IF NOT EXISTS staging;
CREATE SCHEMA IF NOT EXISTS mart;

-- Vérification
SELECT schema_name
FROM information_schema.schemata
WHERE schema_name IN ('raw', 'staging', 'mart')
ORDER BY schema_name;
