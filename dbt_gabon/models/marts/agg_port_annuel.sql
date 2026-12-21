-- Indicateurs annuels par port, construits sur le modèle en étoile
select
    p.port_name                                          as port,
    p.type_site,
    dt.annee,
    count(*)                                             as jours_couverts,
    sum(f.escales_total)                                 as escales,
    sum(f.escales_petroliers)                            as escales_petroliers,
    sum(f.escales_conteneurs)                            as escales_conteneurs,
    round(sum(f.import_t) / 1000)                        as import_kt,
    round(sum(f.export_t) / 1000)                        as export_kt,
    round(sum(f.escales_total)::numeric / count(*), 2)   as escales_par_jour,
    count(*) < 365                                       as annee_incomplete
from {{ ref('fct_port_daily') }} f
join {{ ref('dim_port') }} p  on p.port_id = f.port_id
join {{ ref('dim_date') }} dt on dt.date_jour = f.date_jour
group by p.port_name, p.type_site, dt.annee
