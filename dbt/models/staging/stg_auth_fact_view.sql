select
    cast([Usergroup] as varchar(100)) as usergroup,
    cast([FactView] as varchar(50)) as fact_view,
    cast([Comment] as varchar(400)) as comment
from {{ source('lh_gold', 'tr_auth_permissions_fact_view') }}
