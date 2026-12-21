-- Staging : on type et on renomme, rien de plus. Une ligne = un port x un jour.
with source as (
    select * from {{ source('portwatch', 'portwatch_daily') }}
)

select
    date::date                              as jour,
    portid                                  as port_id,
    trim(portname)                          as port_name,

    portcalls::numeric::int                 as escales_total,
    portcalls_container::numeric::int       as escales_conteneurs,
    portcalls_dry_bulk::numeric::int        as escales_vraquiers,
    portcalls_general_cargo::numeric::int   as escales_cargos,
    portcalls_roro::numeric::int            as escales_rouliers,
    portcalls_tanker::numeric::int          as escales_petroliers,
    portcalls_cargo::numeric::int           as escales_marchandises,

    import::numeric                         as import_t,
    import_cargo::numeric                   as import_marchandises_t,
    import_tanker::numeric                  as import_petroliers_t,
    export::numeric                         as export_t,
    export_cargo::numeric                   as export_marchandises_t,
    export_tanker::numeric                  as export_petroliers_t,

    extracted_at::timestamptz               as extracted_at
from source
