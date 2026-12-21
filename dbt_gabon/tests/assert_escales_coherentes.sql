-- Le total des escales doit être la somme des types de navires.
select *
from {{ ref('fct_port_daily') }}
where escales_marchandises <> escales_conteneurs + escales_vraquiers + escales_cargos + escales_rouliers
   or escales_total <> escales_marchandises + escales_petroliers
