-- Escales GFW : le port de référence est celui du mouillage « intermédiaire » (lieu principal de l'escale).
select
    e.event_id,
    e.vessel_id,
    e.debut,
    e.fin,
    e.duree_h,
    e.in_zee_gabon,
    a ->> 'id'                                          as gfw_port_id,
    a ->> 'flag'                                        as pays_port,
    coalesce(nullif(a ->> 'name', ''), a ->> 'topDestination') as nom_mouillage,
    (a ->> 'atDock')::boolean                           as a_quai,
    (e.payload -> 'port_visit' ->> 'confidence')::int   as confiance
from {{ ref('stg_gfw__events') }} e
cross join lateral (select e.payload -> 'port_visit' -> 'intermediateAnchorage' as a) x
where e.event_type = 'port_visit'
