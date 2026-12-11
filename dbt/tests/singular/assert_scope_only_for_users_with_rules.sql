with users_with_org_rules as (
    select distinct user_id
    from {{ ref('stg_auth_permissions') }}
    where criterion in ('CompanyCode', 'SalesOrg', 'SalesOffice')
    union
    select user_id
    from {{ ref('stg_auth_user_usergroups') }}
    where usergroup = '{{ var("controlling_all_group") }}'
)

select distinct s.user_id
from {{ ref('int_user_scope') }} as s
left join users_with_org_rules as u
    on u.user_id = s.user_id
where u.user_id is null
