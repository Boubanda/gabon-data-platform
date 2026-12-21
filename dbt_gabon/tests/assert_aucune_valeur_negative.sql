select *
from {{ ref('fct_port_daily') }}
where least(escales_total, escales_conteneurs, escales_vraquiers, escales_cargos,
            escales_rouliers, escales_petroliers) < 0
   or least(import_t, export_t) < 0
