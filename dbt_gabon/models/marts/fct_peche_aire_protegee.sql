-- Pêche apparente (GFW, navires de pêche AIS) dans une aire marine protégée.
-- Une ligne par événement de pêche et par aire traversée. regime_peche vient du référentiel
-- aires_marines_protegees (décret gabonais de 2017) : « Interdite » = parc marin ou parc national.
-- La pêche GFW est une estimation algorithmique (« apparente ») : signal à vérifier, pas une preuve.
with peche as (
    select * from {{ ref('stg_gfw__events') }} where event_type = 'fishing'
),
par_aire as (
    select p.*, jsonb_array_elements_text(p.payload -> 'regions' -> 'mpa') as mpa_id
    from peche p
    where jsonb_array_length(coalesce(p.payload -> 'regions' -> 'mpa', '[]'::jsonb)) > 0
)
select
    a.event_id || ':' || a.mpa_id                                      as peche_aire_id,
    a.event_id,
    a.vessel_id, a.nom_navire, a.mmsi, a.pavillon,
    a.debut, a.fin, a.duree_h, a.latitude, a.longitude, a.distance_cote_km,
    a.mpa_id,
    coalesce(m.nom_aire, 'AMP ' || a.mpa_id)                           as nom_aire,
    coalesce(m.type_aire, 'Inconnu')                                   as type_aire,
    coalesce(m.regime_peche, 'Réglementée')                            as regime_peche,
    a.payload -> 'fishing' ->> 'vesselPublicAuthorizationStatus'       as statut_autorisation
from par_aire a
left join {{ ref('aires_marines_protegees') }} m on m.mpa_id = a.mpa_id
