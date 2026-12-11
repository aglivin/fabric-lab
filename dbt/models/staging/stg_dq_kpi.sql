select
    run_date,
    cast(company_code as varchar(20)) as company_code,
    cast(rule_type as varchar(50)) as rule_type,
    cast(records_checked as bigint) as records_checked,
    cast(records_failed as bigint) as records_failed,
    cast(pass_rate as decimal(9, 6)) as pass_rate
from {{ source('lh_gold', 'dq_kpi') }}
