-- Import/export total = marchandises + pétrole, avec 1 tonne de tolérance (arrondis de la source).
select *
from {{ ref('fct_port_daily') }}
where abs(import_t - import_marchandises_t - import_petroliers_t) > 1
   or abs(export_t - export_marchandises_t - export_petroliers_t) > 1
