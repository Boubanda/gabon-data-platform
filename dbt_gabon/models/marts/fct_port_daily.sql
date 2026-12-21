-- Table de FAITS : combien ? (une ligne par port x jour, reliée aux dimensions)
select
    d.port_id,
    d.jour                     as date_jour,
    d.escales_total,
    d.escales_conteneurs,
    d.escales_vraquiers,
    d.escales_cargos,
    d.escales_rouliers,
    d.escales_petroliers,
    d.escales_marchandises,
    d.import_t,
    d.import_marchandises_t,
    d.import_petroliers_t,
    d.export_t,
    d.export_marchandises_t,
    d.export_petroliers_t
from {{ ref('stg_portwatch__daily') }} d
