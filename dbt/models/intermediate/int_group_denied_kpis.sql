{%- set kpi_columns = var('kpi_columns') -%}
with protected_kpis as (
    {%- for kpi_name, column_name in kpi_columns.items() | sort %}
    select cast('{{ kpi_name }}' as varchar(50)) as kpi_name, cast('{{ column_name }}' as varchar(128)) as column_name
    {%- if not loop.last %}
    union all
    {%- endif %}
    {%- endfor %}
),

members as (
    select distinct usergroup, user_id
    from {{ ref('stg_auth_user_usergroups') }}
),

group_sizes as (
    select usergroup, count(*) as member_count
    from members
    group by usergroup
),

user_kpis as (
    select distinct user_id, first_value as kpi_name
    from {{ ref('stg_auth_permissions') }}
    where criterion = 'KPI'
      and operator = 'EQ'
),

granted_members as (
    select m.usergroup, k.kpi_name, count(distinct m.user_id) as granted_count
    from members as m
    inner join user_kpis as k
        on k.user_id = m.user_id
    group by m.usergroup, k.kpi_name
)

select
    s.usergroup,
    p.kpi_name,
    p.column_name
from group_sizes as s
cross join protected_kpis as p
left join granted_members as g
    on g.usergroup = s.usergroup
    and g.kpi_name = p.kpi_name
where coalesce(g.granted_count, 0) < s.member_count
