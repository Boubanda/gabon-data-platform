-- Un événement ne peut pas se terminer avant d'avoir commencé.
select event_id, debut, fin
from {{ ref('stg_gfw__events') }}
where fin < debut
