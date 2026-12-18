-- =====================================================
-- 02_raw.sql : la couche brute (raw)
-- Règle : on stocke les données EXACTEMENT comme elles arrivent.
-- Tout en TEXT : aucune donnée n'est rejetée à l'entrée.
-- On ajoute seulement des informations de traçabilité.
-- =====================================================

DROP TABLE IF EXISTS raw.port_calls;

CREATE TABLE raw.port_calls (
    -- Colonnes telles que reçues (ex : un fichier CSV du port)
    port_name       TEXT,
    vessel_name     TEXT,
    vessel_type     TEXT,
    arrival_date    TEXT,
    departure_date  TEXT,
    cargo_tons      TEXT,

    -- Traçabilité : d'où vient la ligne et quand elle est arrivée
    source_file     TEXT        NOT NULL,
    ingested_at     TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- Données synthétiques, volontairement "sales" (comme dans la vraie vie)
INSERT INTO raw.port_calls
(port_name, vessel_name, vessel_type, arrival_date, departure_date, cargo_tons, source_file)
VALUES
('Owendo',       'Ocean Explorer', 'Cargo',     '2026-01-05 08:00', '2026-01-06 12:00', '12000',  'escales_janvier.csv'),
('Owendo',       'Atlantic Star',  'Tanker',    '2026-01-07 10:00', '2026-01-08 09:00', '8500',   'escales_janvier.csv'),
('Port-Gentil',  'Blue Horizon',   'Container', '2026-01-10 06:00', '2026-01-11 15:00', '15000',  'escales_janvier.csv'),
('owendo ',      'Blue Horizon',   'container', '2026-01-12 14:00', '2026-01-13 11:00', '9000',   'escales_janvier.csv'),
('Owendo',       'Ocean Explorer', 'Cargo',     '2026-01-05 08:00', '2026-01-06 12:00', '12000',  'escales_janvier.csv'),
('Port-Gentil',  'Gabon Pride',    'Cargo',     '2026-01-15 09:00', '2026-01-14 18:00', '7000',   'escales_janvier.csv'),
('Owendo',       'Sea Falcon',     NULL,        '2026-01-16 07:30', NULL,               '-500',   'escales_janvier.csv'),
('Port-Gentil',  'Atlantic Star',  'Tanker',    '2026-01-18 11:00', '2026-01-19 08:00', 'N/A',    'escales_janvier.csv');

-- Vérification
SELECT * FROM raw.port_calls;
