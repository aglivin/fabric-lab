select
    run_date,
    company_code,
    rule_type,
    records_checked,
    records_failed,
    pass_rate
from {{ ref('stg_dq_kpi') }}
