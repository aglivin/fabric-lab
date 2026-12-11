with org_units as (
    select * from {{ ref('int_org_units') }}
),

memberships as (
    select * from {{ ref('stg_auth_user_usergroups') }}
),

directory as (
    select * from {{ ref('stg_user_directory') }}
),

org_rules as (
    select user_id, restriction, criterion, operator, first_value, second_value
    from {{ ref('stg_auth_permissions') }}
    where criterion in ('CompanyCode', 'SalesOrg', 'SalesOffice')
),

restrictions as (
    select distinct user_id, restriction
    from org_rules
),

evaluated as (
    select
        r.user_id,
        r.restriction,
        o.company_code,
        o.sales_org,
        o.sales_office,
        max(case when x.criterion = 'CompanyCode' then 1 else 0 end) as has_company_rule,
        max(case when x.criterion = 'CompanyCode'
                  and {{ scope_value_matches('o.company_code', 'x.operator', 'x.first_value', 'x.second_value') }}
                 then 1 else 0 end) as company_matches,
        max(case when x.criterion = 'SalesOrg' then 1 else 0 end) as has_sales_org_rule,
        max(case when x.criterion = 'SalesOrg'
                  and {{ scope_value_matches('o.sales_org', 'x.operator', 'x.first_value', 'x.second_value') }}
                 then 1 else 0 end) as sales_org_matches,
        max(case when x.criterion = 'SalesOffice' then 1 else 0 end) as has_sales_office_rule,
        max(case when x.criterion = 'SalesOffice'
                  and {{ scope_value_matches('o.sales_office', 'x.operator', 'x.first_value', 'x.second_value') }}
                 then 1 else 0 end) as sales_office_matches
    from restrictions as r
    cross join org_units as o
    inner join org_rules as x
        on x.user_id = r.user_id
        and x.restriction = r.restriction
    group by r.user_id, r.restriction, o.company_code, o.sales_org, o.sales_office
),

granted_by_restriction as (
    select user_id, company_code, sales_org, sales_office, 'restriction' as grant_source
    from evaluated
    where (has_company_rule = 0 or company_matches = 1)
      and (has_sales_org_rule = 0 or sales_org_matches = 1)
      and (has_sales_office_rule = 0 or sales_office_matches = 1)
),

granted_by_group as (
    select g.user_id, o.company_code, o.sales_org, o.sales_office, 'controlling_all' as grant_source
    from memberships as g
    cross join org_units as o
    where g.usergroup = '{{ var("controlling_all_group") }}'
),

granted as (
    select * from granted_by_restriction
    union all
    select * from granted_by_group
)

select
    d.user_id,
    d.upn,
    s.company_code,
    s.sales_org,
    s.sales_office,
    min(s.grant_source) as grant_source
from granted as s
inner join directory as d
    on d.user_id = s.user_id
group by d.user_id, d.upn, s.company_code, s.sales_org, s.sales_office
