-- Le score de risque doit rester entre 0 et 100, et chaque composante respecter son plafond.
select vessel_id, score_risque
from {{ ref('fct_vessel_risk') }}
where score_risque not between 0 and 100
   or pts_coupures > 40 or pts_rencontres > 40 or pts_stationnements > 15
   or pts_aires_protegees > 25 or pts_pavillon > 10 or pts_identite > 15
