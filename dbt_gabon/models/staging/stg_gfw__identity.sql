-- Identité des navires (API Vessels GFW), typée. Une ligne par identifiant GFW (vessel_id).
select
    vessel_id,
    groupe_id,
    nullif(nom, '')                          as nom_registre,
    nullif(imo, '')                          as imo,
    nullif(indicatif, '')                    as indicatif,
    nullif(type_navire, '')                  as type_combine,
    nullif(engin, '')                        as engin,
    nb_registres::int                        as nb_registres,
    nullif(sources_registres, '')            as sources_registres,
    nullif(proprietaires, '')                as proprietaires,
    nb_autorisations::int                    as nb_autorisations,
    nullif(sources_autorisations, '')        as sources_autorisations,
    liste_inn::boolean                       as liste_inn,
    nullif(premiere_emission, '')::date      as premiere_emission,
    nullif(derniere_emission, '')::date      as derniere_emission
from {{ source('gfw', 'gfw_identity') }}
