-- Dimension DATE : quand ? (une ligne par jour couvert par les données)
with bornes as (
    select min(jour) as debut, max(jour) as fin
    from {{ ref('stg_portwatch__daily') }}
)

select
    d::date                                  as date_jour,
    extract(year    from d)::int             as annee,
    extract(quarter from d)::int             as trimestre,
    extract(month   from d)::int             as mois,
    extract(isodow  from d)::int             as jour_semaine,   -- 1 = lundi
    extract(isodow  from d) in (6, 7)        as est_weekend
from bornes, generate_series(debut, fin, interval '1 day') as d
