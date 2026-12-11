{% macro governance_enabled(switch) -%}
    {{ return(execute and flags.WHICH in ['run', 'build'] and var(switch)) }}
{%- endmacro %}

{% macro model_node(model_name) -%}
    {%- for node in graph.nodes.values() if node.resource_type == 'model' and node.name == model_name -%}
        {{ return(node) }}
    {%- endfor -%}
    {{ exceptions.raise_compiler_error("Model " ~ model_name ~ " is not in the project") }}
{%- endmacro %}

{% macro model_relation(model_name) -%}
    {%- set node = model_node(model_name) -%}
    {{ return(api.Relation.create(database=node.database, schema=node.schema, identifier=node.alias, type='table')) }}
{%- endmacro %}

{% macro schema_bound_name(model_name) -%}
    {{ return(model_relation(model_name).include(database=false)) }}
{%- endmacro %}

{% macro existing_relation(model_name) -%}
    {%- set relation = model_relation(model_name) -%}
    {{ return(adapter.get_relation(database=relation.database, schema=relation.schema, identifier=relation.identifier)) }}
{%- endmacro %}

{% macro node_meta(node) -%}
    {{ return(node.config.get('meta', {}) or node.get('meta', {})) }}
{%- endmacro %}

{% macro scope_policy_name() -%}
    {{ return(model_relation('sec_user_directory').schema ~ '.scope_policy') }}
{%- endmacro %}

{% macro scope_function_name() -%}
    {{ return(model_relation('sec_user_directory').schema ~ '.fn_scope') }}
{%- endmacro %}
