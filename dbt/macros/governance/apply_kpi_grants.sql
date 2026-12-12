{% macro kpi_grant_statements(groups, fact_view_grants, denied_kpis) -%}
    {%- set statements = [] -%}
    {%- for node in graph.nodes.values() | sort(attribute='name') if node.resource_type == 'model' -%}
        {%- set fact_view = node_meta(node).get('fact_view') -%}
        {%- if fact_view -%}
            {%- set relation = model_relation(node.name) -%}
            {%- for group in groups -%}
                {%- set verb = 'grant' if (group ~ '|' ~ fact_view) in fact_view_grants else 'deny' -%}
                {%- do statements.append(verb ~ ' select on ' ~ relation ~ ' to [' ~ group ~ ']') -%}
                {%- for column in node.columns.values() | sort(attribute='name') -%}
                    {%- if column.get('meta', {}).get('kpi') in denied_kpis.get(group, []) -%}
                        {%- do statements.append('deny select on ' ~ relation ~ '(' ~ column.name ~ ') to [' ~ group ~ ']') -%}
                    {%- endif -%}
                {%- endfor -%}
            {%- endfor -%}
        {%- endif -%}
    {%- endfor -%}
    {{ return(statements) }}
{%- endmacro %}

{% macro kpi_grants_sql() -%}
    {%- set groups = run_query('select distinct usergroup from ' ~ model_relation('stg_auth_user_usergroups') ~ ' order by usergroup').columns[0].values() -%}
    {%- set fact_view_grants = [] -%}
    {%- for row in run_query('select usergroup, fact_view from ' ~ model_relation('stg_auth_fact_view')) -%}
        {%- do fact_view_grants.append(row[0] ~ '|' ~ row[1]) -%}
    {%- endfor -%}
    {%- set denied_kpis = {} -%}
    {%- for row in run_query('select usergroup, kpi_name from ' ~ model_relation('int_group_denied_kpis')) -%}
        {%- do denied_kpis.setdefault(row[0], []).append(row[1]) -%}
    {%- endfor -%}
    {%- for schema in internal_schemas() -%}
        {%- for group in groups %}
deny select on schema::[{{ schema }}] to [{{ group }}];
        {%- endfor -%}
    {%- endfor -%}
    {%- for statement in kpi_grant_statements(groups, fact_view_grants, denied_kpis) %}
{{ statement }};
    {%- endfor -%}
{%- endmacro %}

{% macro apply_kpi_grants() -%}
    {%- if governance_enabled('apply_grants') -%}
        {{ kpi_grants_sql() }}
    {%- endif -%}
{%- endmacro %}

{% macro print_kpi_grants() -%}
    {{ print(kpi_grants_sql()) }}
{%- endmacro %}
