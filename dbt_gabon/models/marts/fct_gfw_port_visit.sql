-- Faits ESCALES (GFW) dans les ports GABONAIS. Grain : une escale d'un navire dans un port.
-- sejour_long : navire resté plus de 30 jours (désarmé, en réparation, stockage flottant...).
select
    v.event_id,
    v.vessel_id,
    v.gfw_port_id,
    p.zone_portuaire,
    v.debut,
    v.fin,
    v.debut::date                       as date_arrivee,
    e.latitude,
    e.longitude,
    v.duree_h,
    v.a_quai,
    v.confiance,
    v.duree_h > 24 * 30                 as sejour_long
from {{ ref('stg_gfw__port_visits') }} v
join {{ ref('stg_gfw__events') }} e using (event_id)
left join {{ ref('gfw_ports_gabon') }} p using (gfw_port_id)
where v.pays_port = 'GAB'
