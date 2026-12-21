-- Dimension PORT : qui ? (une ligne par port)
select
    port_id,
    port_name,
    locode,
    latitude,
    longitude,
    industrie_principale,
    nb_navires_observes,
    part_export_pays_pct,
    part_import_pays_pct,
    case
        when port_name ilike '%oil terminal%' or port_name = 'Gamba' then 'Terminal pétrolier'
        else 'Port de commerce'
    end as type_site
from {{ ref('stg_portwatch__ports') }}
