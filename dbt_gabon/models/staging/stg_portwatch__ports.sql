with source as (
    select * from {{ source('portwatch', 'portwatch_ports') }}
)

select
    portid                                      as port_id,
    trim(portname)                              as port_name,
    nullif("LOCODE", '')                        as locode,
    lat::numeric(9, 6)                          as latitude,
    lon::numeric(9, 6)                          as longitude,
    vessel_count_total::numeric::int            as nb_navires_observes,
    industry_top1                               as industrie_principale,
    share_country_maritime_export::numeric      as part_export_pays_pct,
    share_country_maritime_import::numeric      as part_import_pays_pct
from source
