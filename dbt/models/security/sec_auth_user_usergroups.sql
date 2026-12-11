select distinct user_id, usergroup
from {{ ref('stg_auth_user_usergroups') }}
