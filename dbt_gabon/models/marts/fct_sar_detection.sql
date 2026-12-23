-- Détections RADAR (Sentinel-1) dans la ZEE du Gabon, triées pour l'analyste.
-- Une détection sans AIS n'est pas forcément suspecte : pirogues et pêche artisanale près des côtes,
-- barges amarrées, structures fixes, desserte des plateformes. Seul ce qui reste est « En mer » (priorité haute).
--   Identifié (AIS)       : la détection correspond à un signal AIS
--   Zone portuaire        : sans AIS, à moins de 15 km d'un port gabonais
--   Bande côtière         : sans AIS, à moins de 20 km de la côte (pêche artisanale, non soumise à l'AIS)
--   Objet fixe probable   : sans AIS, détecté dans un rayon d'environ 2 km au moins 10 jours différents
--   Zone offshore         : sans AIS, à moins de 10 km d'une plateforme (GFW, structures fixes) ou dans une
--                           zone de desserte déduite des stationnements (ref_zones_offshore)
--   En mer                : sans AIS, loin de tout cela -> navire « fantôme » potentiel (priorité haute)
-- Le même jour, deux détections sans AIS distantes de moins de ~2 km sont comptées comme un seul objet
-- (un grand navire peut couvrir deux cellules de 0,01°) : seule la première est « principale ».
{% set km_port = var('sar_km_port', 15) %}
{% set km_cote = var('sar_km_cote', 20) %}
{% set km_plateforme = var('sar_km_plateforme', 10) %}
{% set rayon_deg = 0.02 %}

with d as (
    select * from {{ ref('stg_gfw__sar') }}
),

sans_ais as (
    select * from d where not avec_ais
),

-- Objet fixe : des détections sans AIS dans un rayon de ~2 km, au moins 10 jours différents
recurrence as (
    select a.detection_id, count(distinct b.date_detection) as jours_voisinage
    from sans_ais a
    join sans_ais b
      on abs(a.latitude - b.latitude) <= {{ rayon_deg }}
     and abs(a.longitude - b.longitude) <= {{ rayon_deg }}
    group by 1
),

-- Même jour, détection voisine déjà retenue -> doublon du même objet
doublons as (
    select distinct a.detection_id
    from sans_ais a
    join sans_ais b
      on b.date_detection = a.date_detection
     and b.detection_id < a.detection_id
     and abs(a.latitude - b.latitude) <= {{ rayon_deg }}
     and abs(a.longitude - b.longitude) <= {{ rayon_deg }}
),

dist_port as (
    select d.detection_id,
           min(111.2 * sqrt(power(d.latitude - p.latitude, 2)
                            + power((d.longitude - p.longitude) * cos(radians(d.latitude)), 2))) as km
    from d cross join {{ ref('dim_port_gfw') }} p
    group by 1
),

dist_cote as (
    select d.detection_id,
           min(111.2 * sqrt(power(d.latitude - c.latitude, 2)
                            + power((d.longitude - c.longitude) * cos(radians(d.latitude)), 2))) as km
    from d cross join {{ ref('cote_gabon') }} c
    group by 1
),

dist_plateforme as (
    select d.detection_id,
           min(111.2 * sqrt(power(d.latitude - p.latitude, 2)
                            + power((d.longitude - p.longitude) * cos(radians(d.latitude)), 2))) as km
    from d cross join {{ ref('dim_plateforme_offshore') }} p
    group by 1
),

classe as (
    select
        d.*,
        round(dp.km::numeric, 1)                         as distance_port_km,
        round(dc.km::numeric, 1)                         as distance_cote_km,
        round(dpl.km::numeric, 1)                        as distance_plateforme_km,
        coalesce(r.jours_voisinage, 0)                   as jours_voisinage,
        (db.detection_id is null)                        as detection_principale,
        case
            when d.avec_ais                              then 'Identifié (AIS)'
            when dp.km < {{ km_port }}                   then 'Zone portuaire'
            when dc.km < {{ km_cote }}                   then 'Bande côtière'
            when coalesce(r.jours_voisinage, 0) >= 10    then 'Objet fixe probable'
            when dpl.km < {{ km_plateforme }} or z.cy is not null then 'Zone offshore'
            else 'En mer'
        end                                              as categorie
    from d
    join dist_port dp using (detection_id)
    join dist_cote dc using (detection_id)
    left join dist_plateforme dpl using (detection_id)
    left join recurrence r using (detection_id)
    left join doublons db using (detection_id)
    left join {{ ref('ref_zones_offshore') }} z
           on z.cy = floor(d.latitude * 10) and z.cx = floor(d.longitude * 10)
)

select
    *,
    (categorie = 'En mer' and detection_principale) as priorite_haute
from classe
