with results as (
    select * from {{ ref('stg_dq_result') }}
),

rules as (
    select * from {{ ref('stg_dq_rule') }}
)

select
    r.run_date,
    r.rule_id,
    q.rule_type,
    q.field,
    q.owner_group,
    r.company_code,
    r.records_checked,
    r.records_failed,
    cast(
        case
            when r.records_checked > 0 then 1.0 - cast(r.records_failed as decimal(19, 6)) / r.records_checked
        end as decimal(9, 6)
    ) as pass_rate
from results as r
inner join rules as q
    on q.rule_id = r.rule_id
