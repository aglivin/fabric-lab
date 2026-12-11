select
    cast([Permission-ID] as varchar(20)) as permission_id,
    cast([User-ID] as varchar(20)) as user_id,
    cast([Restriction] as varchar(50)) as restriction,
    cast([Criterion] as varchar(20)) as criterion,
    cast([Operator] as varchar(2)) as operator,
    cast([First Value] as varchar(50)) as first_value,
    cast(nullif([Second Values], '') as varchar(50)) as second_value,
    cast([Comment] as varchar(400)) as comment
from {{ source('lh_gold', 'tr_auth_permissions') }}
