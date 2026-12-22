-- Une détection de priorité haute est forcément sans AIS, classée « En mer » et principale (pas un doublon du jour) ;
-- et toute détection « En mer » principale est de priorité haute.
select detection_id, categorie, priorite_haute, avec_ais, detection_principale
from {{ ref('fct_sar_detection') }}
where priorite_haute <> (categorie = 'En mer' and detection_principale)
   or (priorite_haute and avec_ais)
