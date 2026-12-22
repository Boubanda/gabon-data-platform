-- Zones offshore « habituelles », déduites des données : cellules de 0,1° (~11 km) où au moins 5 navires
-- de service différents stationnent (desserte des plateformes pétrolières). Utilisé par le score de risque
-- et par le tri des détections radar.
select
    floor(latitude * 10)  as cy,
    floor(longitude * 10) as cx,
    count(distinct vessel_id) as nb_navires_service
from {{ ref('stg_gfw__events') }}
where in_zee_gabon and event_type = 'loitering' and type_navire = 'other_non_fishing'
group by 1, 2
having count(distinct vessel_id) >= 5
