-- Aucune escale d'un port étranger (Bata, Sao Tomé...) ne doit se retrouver dans les faits.
select event_id, gfw_port_id
from {{ ref('fct_gfw_port_visit') }}
where gfw_port_id not like 'gab-%'
