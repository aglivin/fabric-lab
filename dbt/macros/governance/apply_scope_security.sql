{% macro scope_criterion_check(parameter, criterion) -%}
(
        {{ parameter }} is null
     or not exists (
            select 1 from {{ schema_bound_name('sec_auth_permissions') }} as p
            where p.user_id = r.user_id and p.restriction = r.restriction
              and p.criterion = '{{ criterion }}')
     or exists (
            select 1 from {{ schema_bound_name('sec_auth_permissions') }} as p
            where p.user_id = r.user_id and p.restriction = r.restriction
              and p.criterion = '{{ criterion }}'
              and {{ scope_value_matches(parameter, 'p.operator', 'p.first_value', 'p.second_value') }})
)
{%- endmacro %}

{% macro scope_function_sql() -%}
create function {{ scope_function_name() }}(@company_code varchar(20), @sales_org varchar(20), @sales_office varchar(20))
returns table
with schemabinding
as
return
select 1 as fn_result
from {{ schema_bound_name('sec_user_directory') }} as ud
where ud.upn = lower(user_name())
  and (
        exists (
            select 1
            from {{ schema_bound_name('sec_auth_user_usergroups') }} as g
            where g.user_id = ud.user_id
              and g.usergroup = '{{ var("controlling_all_group") }}'
        )
     or exists (
            select 1
            from {{ schema_bound_name('sec_auth_permissions') }} as r
            where r.user_id = ud.user_id
              and r.criterion in ('CompanyCode', 'SalesOrg', 'SalesOffice')
              and {{ scope_criterion_check('@company_code', 'CompanyCode') }}
              and {{ scope_criterion_check('@sales_org', 'SalesOrg') }}
              and {{ scope_criterion_check('@sales_office', 'SalesOffice') }}
        )
      )
{%- endmacro %}

{% macro scope_predicates() -%}
    {%- set predicates = [] -%}
    {%- for node in graph.nodes.values() if node.resource_type == 'model' -%}
        {%- set scope = node_meta(node).get('row_scope') -%}
        {%- if scope -%}
            {%- set relation = existing_relation(node.name) -%}
            {%- if relation is none -%}
                {{ exceptions.raise_compiler_error("Row scope table " ~ node.name ~ " does not exist; refusing to publish an incomplete security policy") }}
            {%- endif -%}
            {%- set arguments = [scope.get('company_code', 'null'), scope.get('sales_org', 'null'), scope.get('sales_office', 'null')] -%}
            {%- do predicates.append('add filter predicate ' ~ scope_function_name() ~ '(' ~ arguments | join(', ') ~ ') on ' ~ relation.include(database=false)) -%}
        {%- endif -%}
    {%- endfor -%}
    {{ return(predicates | sort) }}
{%- endmacro %}

{% macro apply_scope_security() -%}
    {%- if governance_enabled('apply_security') -%}
        {%- for name in ['sec_user_directory', 'sec_auth_permissions', 'sec_auth_user_usergroups'] -%}
            {%- if existing_relation(name) is none -%}
                {{ exceptions.raise_compiler_error("Security table " ~ name ~ " does not exist; build the security models first") }}
            {%- endif -%}
        {%- endfor -%}
        {%- set predicates = scope_predicates() -%}
        {%- do run_query('drop security policy if exists ' ~ scope_policy_name()) -%}
        {%- do run_query('drop function if exists ' ~ scope_function_name()) -%}
        {%- do run_query(scope_function_sql()) -%}
        {%- do run_query('create security policy ' ~ scope_policy_name() ~ '\n    ' ~ predicates | join(',\n    ') ~ '\n    with (state = on)') -%}
        {%- do log('Scope security policy ' ~ scope_policy_name() ~ ' applied to ' ~ predicates | length ~ ' tables', info=true) -%}
    {%- endif -%}
{%- endmacro %}

{% macro print_scope_security() -%}
    {{ print(scope_function_sql()) }}
    {{ print('create security policy ' ~ scope_policy_name() ~ '\n    ' ~ scope_predicates() | join(',\n    ') ~ '\n    with (state = on)') }}
{%- endmacro %}
