-- Détections radar Sentinel-1, typées. Une ligne = un jour x une cellule de 0,01° (~1 km) x AIS oui/non x pavillon.
select
    md5(date || '|' || lat || '|' || lon || '|' || matched || '|' || coalesce(flag, ''))  as detection_id,
    date::date                                   as date_detection,
    lat::numeric(7, 2)                           as latitude,
    lon::numeric(7, 2)                           as longitude,
    detections::int                              as nb_detections,
    matched::boolean                             as avec_ais,
    nullif(flag, '')                             as pavillon,
    nullif(vessel_ids, '')::int                  as nb_navires_ais,
    zone_requete
from {{ source('gfw', 'gfw_sar') }}
