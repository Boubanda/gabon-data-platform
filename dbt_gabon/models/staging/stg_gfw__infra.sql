-- Structures offshore fixes (plateformes pétrolières, etc.), typées. Les détections classées « noise »
-- (bruit : vagues, navires au mouillage longtemps confondus avec une structure) sont écartées.
select
    structure_id::text                           as structure_id,
    lat::numeric(9, 5)                           as latitude,
    lon::numeric(9, 5)                           as longitude,
    label                                        as type_structure,
    label_confidence                             as confiance,
    nullif(structure_start_date, '')::date       as premiere_detection,
    nullif(structure_end_date, '')::date         as derniere_detection_structure,
    nb_detections::int                           as nb_detections
from {{ source('gfw', 'gfw_infra') }}
where label <> 'noise'
