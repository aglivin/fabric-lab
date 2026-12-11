select
    cast(user_id as varchar(20)) as user_id,
    cast(lower(upn) as varchar(256)) as upn
from {{ source('lh_gold', 'user_directory') }}
