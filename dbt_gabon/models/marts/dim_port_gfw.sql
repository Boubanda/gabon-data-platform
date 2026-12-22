-- Ports gabonais (identifiants GFW) avec leur position de référence = médiane des positions d'escale.
select
    p.gfw_port_id, p.port_name, p.zone_portuaire, p.type_site,
    percentile_cont(0.5) within group (order by v.latitude)  as latitude,
    percentile_cont(0.5) within group (order by v.longitude) as longitude,
    count(*) as nb_escales
from {{ ref('gfw_ports_gabon') }} p
join {{ ref('fct_gfw_port_visit') }} v using (gfw_port_id)
group by 1, 2, 3, 4
