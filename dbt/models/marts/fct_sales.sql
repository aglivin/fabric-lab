{{ config(post_hook={"sql": "{{ apply_column_masks() }}", "transaction": false}) }}

select
    order_id,
    order_date,
    order_month,
    company_code,
    sales_org,
    sales_office,
    customer_id,
    material_id,
    quantity_kg,
    net_sales_eur,
    cost_of_sales_eur,
    material_margin_eur,
    margin_pct
from {{ ref('int_sales_margin') }}
