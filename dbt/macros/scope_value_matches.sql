{% macro scope_value_matches(value, operator, first_value, second_value) -%}
(
       ({{ operator }} = 'EQ' and {{ value }} = {{ first_value }})
    or ({{ operator }} = 'BT' and {{ value }} between {{ first_value }} and {{ second_value }})
    or ({{ operator }} = 'CP' and {{ value }} like replace({{ first_value }}, '*', '%'))
)
{%- endmacro %}
