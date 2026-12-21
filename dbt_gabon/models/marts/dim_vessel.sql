-- Dimension NAVIRE (GFW) : une ligne par navire, attributs du dernier événement observé.
with ranked as (
    select
        vessel_id, nom_navire, mmsi, pavillon, type_navire, fin,
        row_number() over (partition by vessel_id order by fin desc nulls last, event_id) as rn,
        count(*)     over (partition by vessel_id) as nb_evenements,
        min(debut)   over (partition by vessel_id) as premier_evenement,
        max(fin)     over (partition by vessel_id) as dernier_evenement
    from {{ ref('stg_gfw__events') }}
)
select
    vessel_id,
    nom_navire,
    mmsi,
    pavillon,
    type_navire,
    case type_navire
        when 'cargo'             then 'Cargo / marchandises'
        when 'passenger'         then 'Passagers'
        when 'fishing'           then 'Pêche'
        when 'carrier'           then 'Transporteur frigorifique'
        when 'other_non_fishing' then 'Autre (offshore, remorqueur, service)'
        when 'gear'              then 'Engin de pêche (balise)'
        else 'Inconnu / autre'
    end as categorie_navire,
    nb_evenements,
    premier_evenement,
    dernier_evenement
from ranked
where rn = 1
