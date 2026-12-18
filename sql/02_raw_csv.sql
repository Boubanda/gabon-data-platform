-- =====================================================
-- 02_raw_csv.sql : chargement en masse dans la couche raw
-- Remplace 02_raw.sql quand on travaille avec un vrai volume.
-- COPY lit le fichier CSV directement : bien plus rapide que des INSERT.
-- =====================================================
\timing on

DROP TABLE IF EXISTS raw.port_calls CASCADE;

CREATE TABLE raw.port_calls (
    port_name       TEXT,
    vessel_name     TEXT,
    vessel_type     TEXT,
    arrival_date    TEXT,
    departure_date  TEXT,
    cargo_tons      TEXT,
    source_file     TEXT        NOT NULL,
    ingested_at     TIMESTAMPTZ NOT NULL DEFAULT now()
);

COPY raw.port_calls
    (port_name, vessel_name, vessel_type, arrival_date, departure_date, cargo_tons, source_file)
FROM '/data/port_calls.csv'
WITH (FORMAT csv, HEADER true);

-- Vérification
SELECT COUNT(*) AS lignes_chargees FROM raw.port_calls;
SELECT * FROM raw.port_calls LIMIT 5;
