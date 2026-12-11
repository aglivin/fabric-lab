select
    cast(rule_id as varchar(20)) as rule_id,
    cast(asset_id as varchar(20)) as asset_id,
    cast(rule_type as varchar(50)) as rule_type,
    cast(field as varchar(100)) as field,
    cast(description as varchar(400)) as description,
    cast(owner_group as varchar(100)) as owner_group
from {{ source('lh_gold', 'dq_rule') }}
