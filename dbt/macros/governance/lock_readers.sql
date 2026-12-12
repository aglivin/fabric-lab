{% macro reader_schemas() -%}
    {%- set schemas = [] -%}
    {%- for node in graph.nodes.values() if node.resource_type == 'model' -%}
        {%- set meta = node_meta(node) -%}
        {%- if meta.get('fact_view') or meta.get('row_scope') -%}
            {%- set schema = model_relation(node.name).schema -%}
            {%- if schema not in schemas -%}
                {%- do schemas.append(schema) -%}
            {%- endif -%}
        {%- endif -%}
    {%- endfor -%}
    {{ return(schemas | sort) }}
{%- endmacro %}

{% macro internal_schemas() -%}
    {%- set schemas = [] -%}
    {%- for node in graph.nodes.values() if node.resource_type == 'model' -%}
        {%- set schema = model_relation(node.name).schema -%}
        {%- if schema not in schemas and schema not in reader_schemas() -%}
            {%- do schemas.append(schema) -%}
        {%- endif -%}
    {%- endfor -%}
    {{ return(schemas | sort) }}
{%- endmacro %}

{% macro reader_schema_filter() -%}
    {%- set quoted = [] -%}
    {%- for schema in reader_schemas() -%}
        {%- do quoted.append("'" ~ schema ~ "'") -%}
    {%- endfor -%}
    {{ return(quoted | join(', ') if quoted else "''") }}
{%- endmacro %}

{% macro granted_readers_sql() -%}
select distinct pr.name as principal_name, s.name as schema_name
from sys.database_permissions as pe
inner join sys.database_principals as pr on pr.principal_id = pe.grantee_principal_id
inner join sys.objects as o on o.object_id = pe.major_id
inner join sys.schemas as s on s.schema_id = o.schema_id
where pe.class = 1
  and pe.permission_name = 'SELECT'
  and pe.state in ('G', 'W')
  and pr.type <> 'R'
  and pr.name <> 'public'
  and s.name in ({{ reader_schema_filter() }})
{%- endmacro %}

{% macro locked_readers_sql() -%}
select distinct pr.name as principal_name, s.name as schema_name
from sys.database_permissions as pe
inner join sys.database_principals as pr on pr.principal_id = pe.grantee_principal_id
inner join sys.schemas as s on s.schema_id = pe.major_id
where pe.class = 3
  and pe.permission_name = 'SELECT'
  and pe.state = 'D'
  and s.name in ({{ reader_schema_filter() }})
{%- endmacro %}

{% macro lock_readers() -%}
    {%- if governance_enabled('apply_security') -%}
        {%- for row in run_query(granted_readers_sql()) %}
deny select on schema::[{{ row[1] }}] to [{{ row[0] }}];
        {%- endfor -%}
    {%- endif -%}
{%- endmacro %}

{% macro unlock_readers() -%}
    {%- if governance_enabled('apply_security') -%}
        {%- set policy = run_query("select count(*) from sys.security_policies where object_id = object_id('" ~ scope_policy_name() ~ "') and is_enabled = 1") -%}
        {%- if policy.columns[0].values()[0] == 0 -%}
            {{ exceptions.raise_compiler_error("Security policy " ~ scope_policy_name() ~ " is missing or disabled; readers stay denied") }}
        {%- endif -%}
        {%- do assert_column_masks() -%}
        {%- for row in run_query(locked_readers_sql()) %}
revoke select on schema::[{{ row[1] }}] from [{{ row[0] }}];
        {%- endfor -%}
    {%- endif -%}
{%- endmacro %}
