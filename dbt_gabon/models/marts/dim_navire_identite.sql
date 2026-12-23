-- IDENTITÉ des navires : relie chaque identifiant GFW (vessel_id) au navire réel (navire_id).
-- GFW crée un nouvel identifiant quand un navire change de nom ou cesse d'émettre son nom : un même navire
-- peut donc avoir plusieurs identifiants, et ses coupures AIS, rencontres, etc. se retrouver dispersées.
-- Regroupement, du plus sûr au plus large :
--   1. Regroupement GFW : l'API Vessels rattache plusieurs identités AIS au même navire (groupe_id)
--   2. Même MMSI, nom compatible : identités qui partagent un MMSI valide (9 chiffres) sans jamais émettre
--      deux noms différents (typiquement « NOM » + « sans nom », ou « GUO JI 839 » / « GUOJI839 »)
-- Un MMSI émis sous deux noms différents n'est PAS regroupé : c'est signalé (mmsi_noms_differents).
-- vessel_id_principal = identité de référence du navire (avec un nom, la plus récente).
with v as (
    select vessel_id, nom_navire, mmsi, dernier_evenement from {{ ref('dim_vessel') }}
),
base as (
    select v.*, coalesce(i.groupe_id, v.vessel_id) as groupe_gfw,
           i.imo, i.indicatif, i.engin, i.type_combine, i.nb_registres, i.sources_registres, i.proprietaires,
           i.nb_autorisations, i.sources_autorisations, i.liste_inn
    from v left join {{ ref('stg_gfw__identity') }} i using (vessel_id)
),
par_mmsi as (
    select mmsi,
           count(distinct regexp_replace(upper(nom_navire), '[^A-Z0-9]', '', 'g')) as nb_noms,
           count(distinct groupe_gfw)                                             as nb_groupes
    from base
    where mmsi ~ '^[0-9]{9}$'
    group by 1
),
cle as (
    select
        b.*,
        case when p.nb_noms <= 1 and p.nb_groupes > 1 then 'mmsi-' || b.mmsi else b.groupe_gfw end as navire_id,
        case when p.nb_noms <= 1 and p.nb_groupes > 1 then 'Même MMSI, nom compatible'
             when count(*) over (partition by b.groupe_gfw) > 1 then 'Regroupement GFW'
             else 'Identité unique' end                                                          as methode_regroupement,
        coalesce(p.nb_noms, 0) > 1                                                               as mmsi_noms_differents
    from base b left join par_mmsi p using (mmsi)
),
principal as (
    select navire_id, vessel_id as vessel_id_principal,
           row_number() over (partition by navire_id
                              order by (nom_navire is null), dernier_evenement desc nulls last, vessel_id) as rn
    from cle
)
select
    c.vessel_id, c.navire_id, p.vessel_id_principal, c.nom_navire, c.mmsi,
    count(*) over (partition by c.navire_id)                       as nb_identites,
    c.methode_regroupement, c.mmsi_noms_differents,
    c.imo, c.indicatif, c.engin, c.type_combine, c.nb_registres, c.sources_registres, c.proprietaires,
    c.nb_autorisations, c.sources_autorisations, c.liste_inn
from cle c
join principal p on p.navire_id = c.navire_id and p.rn = 1
