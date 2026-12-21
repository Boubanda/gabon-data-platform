-- Un test dbt renvoie les lignes FAUTIVES : 0 ligne = test réussi.
-- Règle : jamais deux lignes pour le même port le même jour (pas de doublon).
select port_id, date_jour, count(*) as nb
from {{ ref('fct_port_daily') }}
group by port_id, date_jour
having count(*) > 1
