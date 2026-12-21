-- Événements GFW : extraction des champs communs depuis le JSON brut.
-- in_zee_gabon : l'événement se situe dans la ZEE du Gabon (code Marine Regions 8476).
with source as (
    select event_id, event_type, payload::jsonb as payload, ingested_at
    from {{ source('gfw', 'gfw_events') }}
)

select
    event_id,
    event_type,
    (payload ->> 'start')::timestamptz                                as debut,
    (payload ->> 'end')::timestamptz                                  as fin,
    round((extract(epoch from (payload ->> 'end')::timestamptz
                            - (payload ->> 'start')::timestamptz) / 3600)::numeric, 2) as duree_h,
    (payload -> 'position' ->> 'lat')::numeric(9, 4)                  as latitude,
    (payload -> 'position' ->> 'lon')::numeric(9, 4)                  as longitude,
    coalesce((payload -> 'regions' -> 'eez') ? '8476', false)         as in_zee_gabon,
    (payload -> 'distances' ->> 'startDistanceFromShoreKm')::numeric  as distance_cote_km,
    (payload -> 'distances' ->> 'startDistanceFromPortKm')::numeric   as distance_port_km,
    payload -> 'vessel' ->> 'id'                                      as vessel_id,
    nullif(trim(payload -> 'vessel' ->> 'name'), '')                  as nom_navire,
    payload -> 'vessel' ->> 'ssvid'                                   as mmsi,
    payload -> 'vessel' ->> 'flag'                                    as pavillon,
    coalesce(payload -> 'vessel' ->> 'type', 'unknown')               as type_navire,
    payload,
    ingested_at
from source
