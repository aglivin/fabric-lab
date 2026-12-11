select
    run_date,
    cast(rule_id as varchar(20)) as rule_id,
    cast(company_code as varchar(20)) as company_code,
    cast(records_checked as bigint) as records_checked,
    cast(records_failed as bigint) as records_failed
from {{ source('lh_gold', 'dq_result') }}
