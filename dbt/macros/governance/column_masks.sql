{% macro missing_column_masks(node, relation) -%}
    {%- set masks = {} -%}
    {%- for column in node['columns'].values() if column.get('meta', {}).get('mask') -%}
        {%- do masks.update({column['name']: column['meta']['mask']}) -%}
    {%- endfor -%}
    {%- if masks -%}
        {%- set query = "select name from sys.masked_columns where is_masked = 1 and object_id = object_id('" ~ relation.schema ~ "." ~ relation.identifier ~ "')" -%}
        {%- for name in run_query(query).columns[0].values() -%}
            {%- do masks.pop(name, none) -%}
        {%- endfor -%}
    {%- endif -%}
    {{ return(masks) }}
{%- endmacro %}

{% macro apply_column_masks() -%}
    {%- if governance_enabled('apply_security') -%}
        {%- for name, mask in missing_column_masks(model, this).items() %}
alter table {{ this.include(database=false) }} alter column {{ name }} add masked with (function = '{{ mask }}');
        {%- endfor -%}
    {%- endif -%}
{%- endmacro %}

{% macro assert_column_masks() -%}
    {%- for node in graph.nodes.values() if node.resource_type == 'model' -%}
        {%- set relation = existing_relation(node.name) if node['columns'].values() | selectattr('meta.mask', 'defined') | list else none -%}
        {%- if relation is not none and missing_column_masks(node, relation) -%}
            {{ exceptions.raise_compiler_error("Columns " ~ missing_column_masks(node, relation).keys() | join(', ') ~ " of " ~ relation ~ " are not masked; rebuild " ~ node.name ~ "; readers stay denied") }}
        {%- endif -%}
    {%- endfor -%}
{%- endmacro %}
