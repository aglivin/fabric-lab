with from_results as (
    select run_date, company_code, rule_type, sum(records_checked) as records_checked, sum(records_failed) as records_failed
    from {{ ref('fct_dq_results') }}
    group by run_date, company_code, rule_type
)

select k.run_date, k.company_code, k.rule_type, k.records_checked, r.records_checked as recomputed_checked
from {{ ref('mart_dq_kpi') }} as k
left join from_results as r
    on r.run_date = k.run_date
    and r.company_code = k.company_code
    and r.rule_type = k.rule_type
where r.run_date is null
   or r.records_checked <> k.records_checked
   or r.records_failed <> k.records_failed
