-- =====================================================
-- 05_raw_portwatch.sql : données RÉELLES (IMF PortWatch) dans la couche raw
-- Source : IMF PortWatch (FMI + Université d'Oxford), données UN Global Platform
-- Une ligne = un port, un jour : nombre d'escales par type de navire
--             et volumes estimés d'import / export (en tonnes métriques)
-- =====================================================
\timing on

-- Référentiel des ports
-- Idempotent : la table est créée une seule fois, puis vidée et rechargée à chaque exécution
-- (on ne la supprime pas : la couche staging s'appuie dessus)
CREATE TABLE IF NOT EXISTS raw.portwatch_ports (
    portid TEXT, portname TEXT, country TEXT, "ISO3" TEXT, continent TEXT,
    fullname TEXT, lat TEXT, lon TEXT,
    vessel_count_total TEXT, vessel_count_container TEXT, vessel_count_dry_bulk TEXT,
    vessel_count_general_cargo TEXT, "vessel_count_RoRo" TEXT, vessel_count_tanker TEXT,
    industry_top1 TEXT, industry_top2 TEXT, industry_top3 TEXT,
    share_country_maritime_import TEXT, share_country_maritime_export TEXT,
    "LOCODE" TEXT, pageid TEXT, countrynoaccents TEXT, "ObjectId" TEXT,
    extracted_at TEXT
);
TRUNCATE raw.portwatch_ports;
COPY raw.portwatch_ports FROM '/data/portwatch_ports_gab.csv' WITH (FORMAT csv, HEADER match);

-- Activité quotidienne
CREATE TABLE IF NOT EXISTS raw.portwatch_daily (
    date TEXT, year TEXT, month TEXT, day TEXT,
    portid TEXT, portname TEXT, country TEXT, "ISO3" TEXT,
    portcalls_container TEXT, portcalls_dry_bulk TEXT, portcalls_general_cargo TEXT,
    portcalls_roro TEXT, portcalls_tanker TEXT, portcalls_cargo TEXT, portcalls TEXT,
    import_container TEXT, import_dry_bulk TEXT, import_general_cargo TEXT,
    import_roro TEXT, import_tanker TEXT, import_cargo TEXT, import TEXT,
    export_container TEXT, export_dry_bulk TEXT, export_general_cargo TEXT,
    export_roro TEXT, export_tanker TEXT, export_cargo TEXT, export TEXT,
    "ObjectId" TEXT,
    extracted_at TEXT,
    ingested_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
TRUNCATE raw.portwatch_daily;
COPY raw.portwatch_daily (
    date, year, month, day, portid, portname, country, "ISO3",
    portcalls_container, portcalls_dry_bulk, portcalls_general_cargo,
    portcalls_roro, portcalls_tanker, portcalls_cargo, portcalls,
    import_container, import_dry_bulk, import_general_cargo,
    import_roro, import_tanker, import_cargo, import,
    export_container, export_dry_bulk, export_general_cargo,
    export_roro, export_tanker, export_cargo, export,
    "ObjectId", extracted_at
) FROM '/data/portwatch_daily_gab.csv' WITH (FORMAT csv, HEADER match);

-- Vérification
SELECT portname, COUNT(*) AS jours, MIN(date) AS debut, MAX(date) AS fin,
       SUM(portcalls::int) AS escales_totales
FROM raw.portwatch_daily
GROUP BY portname
ORDER BY escales_totales DESC;
