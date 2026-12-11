select
    cast([User] as varchar(20)) as user_id,
    cast([Usergroup] as varchar(100)) as usergroup
from {{ source('lh_gold', 'tr_auth_permissions_user_usergroups') }}
