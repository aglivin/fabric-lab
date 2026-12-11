with controlling_users as (
    select distinct g.user_id
    from {{ ref('stg_auth_user_usergroups') }} as g
    inner join {{ ref('stg_user_directory') }} as d
        on d.user_id = g.user_id
    where g.usergroup = '{{ var("controlling_all_group") }}'
),

expected as (
    select count(*) as org_units
    from {{ ref('int_org_units') }}
)

select c.user_id, count(s.company_code) as visible_org_units, max(e.org_units) as org_units
from controlling_users as c
cross join expected as e
left join {{ ref('int_user_scope') }} as s
    on s.user_id = c.user_id
group by c.user_id
having count(s.company_code) <> max(e.org_units)
