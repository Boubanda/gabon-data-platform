-- Taux d'OPACITÉ mensuel : part des détections radar sans AIS correspondant.
-- Calculé sur toutes les détections, puis au large : hors ports et hors bande côtière de 20 km,
-- où le trafic local sans AIS (pirogues, pêche artisanale) est normal.
select
    date_trunc('month', date_detection)::date                                         as mois,
    sum(nb_detections)                                                                as detections,
    sum(nb_detections) filter (where not avec_ais)                                    as detections_sans_ais,
    count(*) filter (where priorite_haute)                                            as fantomes_en_mer,
    round(100.0 * sum(nb_detections) filter (where not avec_ais)
          / nullif(sum(nb_detections), 0), 1)                                         as taux_opacite_pct,
    round(100.0 * sum(nb_detections) filter (where not avec_ais and categorie not in ('Zone portuaire', 'Bande côtière'))
          / nullif(sum(nb_detections) filter (where categorie not in ('Zone portuaire', 'Bande côtière')), 0), 1)
                                                                                      as taux_opacite_large_pct,
    count(distinct date_detection)                                                    as jours_avec_passage_satellite
from {{ ref('fct_sar_detection') }}
group by 1
