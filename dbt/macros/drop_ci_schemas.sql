{% macro drop_ci_schemas() -%}
    {%- if target.name in ['test', 'prod'] -%}
        {{ exceptions.raise_compiler_error("drop_ci_schemas only runs on the dev target") }}
    {%- endif -%}
    {%- for layer in ['staging', 'intermediate', 'security', 'marts'] -%}
        {%- set schema_name = target.schema ~ '_' ~ layer -%}
        {%- do adapter.drop_schema(api.Relation.create(database=target.database, schema=schema_name)) -%}
        {%- do log('Dropped schema ' ~ schema_name, info=true) -%}
    {%- endfor -%}
{%- endmacro %}
