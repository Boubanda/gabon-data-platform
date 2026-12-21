-- Alertes maritimes dans la ZEE du Gabon (signaux à investiguer, PAS des preuves d'infraction).
--   coupure_ais            : transpondeur AIS coupé (GFW : « intentionalDisabling »), balises de filets exclues
--   rencontre_en_mer       : deux navires côte à côte en mer (possible transbordement)
--   stationnement_prolonge : navire quasi immobile en mer > 24 h, à plus de 5 km d'un port
with e as (
    select * from {{ ref('stg_gfw__events') }} where in_zee_gabon
)
select
    event_id,
    'coupure_ais'                                       as type_alerte,
    vessel_id, debut, fin, duree_h, latitude, longitude, distance_cote_km,
    null::text                                          as navire_rencontre_id,
    null::text                                          as detail
from e
where event_type = 'gap'
  and type_navire <> 'gear'
  and coalesce((payload -> 'gap' ->> 'intentionalDisabling')::boolean, false)

union all
select
    event_id,
    'rencontre_en_mer',
    vessel_id, debut, fin, duree_h, latitude, longitude, distance_cote_km,
    payload -> 'encounter' -> 'vessel' ->> 'id',
    payload -> 'encounter' ->> 'type'
from e
where event_type = 'encounter'

union all
select
    event_id,
    'stationnement_prolonge',
    vessel_id, debut, fin, duree_h, latitude, longitude, distance_cote_km,
    null,
    null
from e
where event_type = 'loitering'
  and duree_h > 24
  and coalesce(distance_port_km, 0) > 5
