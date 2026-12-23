-- Plateformes et structures offshore de la ZEE du Gabon, avec leur état.
-- GFW date chaque structure de sa première à sa dernière détection (jusqu'à ~3 mois avant aujourd'hui).
-- Une structure vue dans les 6 mois précédant la donnée la plus récente est considérée « en service ».
with s as (
    select * from {{ ref('stg_gfw__infra') }}
),
ref as (
    select max(coalesce(derniere_detection_structure, current_date)) as date_ref from s
)
select
    s.*,
    case s.type_structure when 'oil' then 'Pétrole' when 'wind' then 'Éolien' else 'Inconnu' end as type_libelle,
    (s.derniere_detection_structure is null
     or s.derniere_detection_structure >= ref.date_ref - interval '6 months')                    as en_service
from s cross join ref
