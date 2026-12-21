-- Trafic mensuel par zone portuaire gabonaise (GFW) : escales et navires distincts par catégorie.
select
    f.zone_portuaire,
    date_trunc('month', f.debut)::date                                   as mois,
    count(*)                                                             as nb_escales,
    count(distinct f.vessel_id)                                          as nb_navires,
    count(*) filter (where v.type_navire = 'cargo')                      as escales_cargo,
    count(*) filter (where v.type_navire = 'passenger')                  as escales_passagers,
    count(*) filter (where v.type_navire = 'other_non_fishing')          as escales_offshore_service,
    count(*) filter (where v.type_navire = 'fishing')                    as escales_peche,
    round(percentile_cont(0.5) within group (order by f.duree_h)::numeric, 1) as duree_mediane_h
from {{ ref('fct_gfw_port_visit') }} f
join {{ ref('dim_vessel') }} v using (vessel_id)
where not f.sejour_long
group by 1, 2
