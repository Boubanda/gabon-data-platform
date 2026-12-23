-- SCORE DE RISQUE par navire (0 à 100), sur la fenêtre GFW (365 jours), ZEE du Gabon.
-- Score à base de règles, volontairement TRANSPARENT : chaque point est expliqué dans « motifs ».
-- C'est un outil de priorisation (quels navires regarder en premier), pas une accusation.
--
--   (version 2 : plafonds progressifs pour départager les cas, rencontres pondérées selon leur type)
--   Composante                       Règle                                                    Max
--   Coupures AIS volontaires         10 pts la 1re, +5 par coupure suivante (max 30),
--                                    +1 pt par 24 h de coupure cumulées (max 10)               40
--   Rencontres en mer                20 pts si un transporteur frigorifique est impliqué
--                                    (transbordement possible), 5 pts entre navires de pêche
--                                    (pêche en bœuf probable), max 30 ; +10 si navire de
--                                    pêche sans autorisation publique correspondante (GFW)    40
--   Stationnements inhabituels       5 pts par stationnement > 24 h hors des zones offshore
--                                    habituelles (voir zones_offshore)                         15
--   Pavillon                         10 pts si pavillon inconnu, 5 si pavillon de complaisance 10
--   Pêche en zone interdite          15 pts au 1er épisode (parc marin, parc national), +1 par
--                                    épisode suivant                                            25
--   Identité                         5 pts si le navire n'a pas de nom, 5 si navire de pêche
--                                    sans aucune autorisation publique (registres GFW), 5 si
--                                    son MMSI est émis sous plusieurs noms                      15
-- (version 3) Le score est calculé par NAVIRE RÉEL : les identifiants GFW d'un même navire sont regroupés
-- (dim_navire_identite) et tous ses événements sont rattachés à son identité principale (vessel_id).
with e as (
    select ni.vessel_id_principal as vessel_id, s.event_type, s.type_navire, s.payload, s.duree_h,
           s.latitude, s.longitude, s.distance_port_km
    from {{ ref('stg_gfw__events') }} s
    join {{ ref('dim_navire_identite') }} ni on ni.vessel_id = s.vessel_id
    where s.in_zee_gabon
),

identite as (
    select navire_id,
           max(nb_identites)                                    as nb_identites,
           bool_or(mmsi_noms_differents)                        as mmsi_noms_differents,
           coalesce(max(nb_autorisations), 0)                   as nb_autorisations,
           coalesce(max(nb_registres), 0)                       as nb_registres,
           bool_or(coalesce(liste_inn, false))                  as liste_inn,
           max(imo)                                             as imo
    from {{ ref('dim_navire_identite') }}
    group by 1
),

-- Zones offshore « habituelles » : voir le modèle ref_zones_offshore.
zones_offshore as (
    select cy, cx from {{ ref('ref_zones_offshore') }}
),

coupures as (
    select vessel_id, count(*) as nb_coupures, sum(duree_h) as h_coupures, max(duree_h) as max_coupure_h
    from e
    where event_type = 'gap' and type_navire <> 'gear'
      and coalesce((payload -> 'gap' ->> 'intentionalDisabling')::boolean, false)
    group by 1
),

rencontres as (
    select vessel_id, count(*) as nb_rencontres,
           count(*) filter (where payload -> 'encounter' ->> 'type' like '%carrier%') as nb_rencontres_transporteur,
           bool_or(type_navire = 'fishing' and payload -> 'encounter' ->> 'mainVesselPublicAuthorizationStatus'
                   = 'not_matching_relevant_public_authorization') as peche_sans_autorisation
    from e
    where event_type = 'encounter'
    group by 1
),

stationnements as (
    select l.vessel_id, count(*) as nb_stationnements, sum(l.duree_h) as h_stationnements
    from e l
    left join zones_offshore z on floor(l.latitude * 10) = z.cy and floor(l.longitude * 10) = z.cx
    where l.event_type = 'loitering' and l.duree_h > 24 and coalesce(l.distance_port_km, 0) > 5
      and z.cy is null
      -- ni à moins de 10 km d'une plateforme réelle (GFW) : la desserte d'une plateforme est normale
      and not exists (
          select 1 from {{ ref('dim_plateforme_offshore') }} p
          where abs(p.latitude - l.latitude) < 0.1 and abs(p.longitude - l.longitude) < 0.1
            and 111.2 * sqrt(power(p.latitude - l.latitude, 2)
                             + power((p.longitude - l.longitude) * cos(radians(l.latitude)), 2))
                < {{ var('sar_km_plateforme', 10) }})
    group by 1
),

-- Pêche dans une aire où elle est interdite (parc marin, parc national)
peche_interdite as (
    select ni.vessel_id_principal as vessel_id, count(*) as nb_peches_interdites,
           string_agg(distinct a.detail, ', ') as aires_interdites
    from {{ ref('fct_maritime_alert') }} a
    join {{ ref('dim_navire_identite') }} ni on ni.vessel_id = a.vessel_id
    where a.type_alerte = 'peche_zone_interdite'
    group by 1
),

points as (
    select
        v.vessel_id, v.nom_navire, v.mmsi, v.pavillon, v.categorie_navire,
        coalesce(c.nb_coupures, 0)       as nb_coupures,
        coalesce(r.nb_rencontres, 0)     as nb_rencontres,
        coalesce(s.nb_stationnements, 0) as nb_stationnements,
        coalesce(r.peche_sans_autorisation, false) as peche_sans_autorisation,
        coalesce(r.nb_rencontres_transporteur, 0) as nb_rencontres_transporteur,
        case when coalesce(c.nb_coupures, 0) = 0 then 0
             else least(30, 10 + 5 * (c.nb_coupures - 1)) + least(10, floor(c.h_coupures / 24))::int
        end as pts_coupures,
        least(30, 20 * coalesce(r.nb_rencontres_transporteur, 0)
                  + 5 * (coalesce(r.nb_rencontres, 0) - coalesce(r.nb_rencontres_transporteur, 0)))
          + case when r.peche_sans_autorisation then 10 else 0 end as pts_rencontres,
        least(15, 5 * coalesce(s.nb_stationnements, 0)) as pts_stationnements,
        coalesce(pi.nb_peches_interdites, 0) as nb_peches_interdites,
        pi.aires_interdites,
        case when coalesce(pi.nb_peches_interdites, 0) = 0 then 0
             else least(25, 15 + (pi.nb_peches_interdites - 1)) end as pts_aires_protegees,
        case when v.pavillon is null then 10 when pc.iso3 is not null then 5 else 0 end as pts_pavillon,
        least(15, case when v.nom_navire is null then 5 else 0 end
                  + case when v.type_navire = 'fishing' and idt.nb_autorisations = 0 then 5 else 0 end
                  + case when idt.mmsi_noms_differents then 5 else 0 end) as pts_identite,
        ni.navire_id, idt.nb_identites, idt.imo, idt.nb_registres, idt.nb_autorisations, idt.liste_inn,
        idt.mmsi_noms_differents, v.type_navire as type_navire_gfw,
        c.h_coupures, c.max_coupure_h, s.h_stationnements
    from {{ ref('dim_vessel') }} v
    join {{ ref('dim_navire_identite') }} ni on ni.vessel_id = v.vessel_id and ni.vessel_id = ni.vessel_id_principal
    join identite idt on idt.navire_id = ni.navire_id
    left join coupures c on c.vessel_id = v.vessel_id
    left join rencontres r on r.vessel_id = v.vessel_id
    left join stationnements s on s.vessel_id = v.vessel_id
    left join peche_interdite pi on pi.vessel_id = v.vessel_id
    left join {{ ref('pavillons_complaisance') }} pc on pc.iso3 = v.pavillon
    where v.type_navire <> 'gear'              -- balises de filets : pas des navires
)

select
    *,
    least(100, pts_coupures + pts_rencontres + pts_stationnements + pts_aires_protegees + pts_pavillon + pts_identite) as score_risque,
    case
        when least(100, pts_coupures + pts_rencontres + pts_stationnements + pts_aires_protegees + pts_pavillon + pts_identite) >= 60 then 'Critique'
        when least(100, pts_coupures + pts_rencontres + pts_stationnements + pts_aires_protegees + pts_pavillon + pts_identite) >= 35 then 'Élevé'
        when least(100, pts_coupures + pts_rencontres + pts_stationnements + pts_aires_protegees + pts_pavillon + pts_identite) >= 15 then 'Modéré'
        else 'Faible'
    end as niveau_risque,
    concat_ws(' · ',
        case when nb_coupures > 0 then nb_coupures || ' coupure(s) AIS (' || round(h_coupures) || ' h au total)' end,
        case when nb_rencontres_transporteur > 0
             then nb_rencontres_transporteur || ' rencontre(s) avec un transporteur frigorifique' end,
        case when nb_rencontres > nb_rencontres_transporteur
             then (nb_rencontres - nb_rencontres_transporteur) || ' rencontre(s) entre navires de pêche' end,
        case when peche_sans_autorisation then 'pêche sans autorisation publique correspondante' end,
        case when nb_peches_interdites > 0
             then nb_peches_interdites || ' épisode(s) de pêche en zone interdite (' || aires_interdites || ')' end,
        case when nb_stationnements > 0 then nb_stationnements || ' stationnement(s) hors zones offshore' end,
        case when pts_pavillon = 10 then 'pavillon inconnu' when pts_pavillon = 5 then 'pavillon de complaisance (' || pavillon || ')' end,
        case when nom_navire is null then 'navire sans nom' end,
        case when type_navire_gfw = 'fishing' and nb_autorisations = 0
             then 'navire de pêche sans autorisation publique connue' end,
        case when mmsi_noms_differents then 'MMSI émis sous plusieurs noms' end,
        case when nb_identites > 1 then nb_identites || ' identités AIS regroupées' end
    ) as motifs
from points
