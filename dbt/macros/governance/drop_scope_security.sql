{% macro drop_scope_security() -%}
    {%- if governance_enabled('apply_security') -%}
        drop security policy if exists {{ scope_policy_name() }};
        drop function if exists {{ scope_function_name() }};
    {%- endif -%}
{%- endmacro %}
