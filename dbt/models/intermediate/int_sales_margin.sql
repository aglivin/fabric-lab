select
    order_id,
    order_date,
    datefromparts(year(order_date), month(order_date), 1) as order_month,
    company_code,
    sales_org,
    sales_office,
    customer_id,
    material_id,
    quantity_kg,
    net_sales_eur,
    cost_of_sales_eur,
    material_margin_eur,
    cast(net_sales_eur - cost_of_sales_eur as decimal(18, 2)) as material_margin_calc_eur,
    cast(material_margin_eur - (net_sales_eur - cost_of_sales_eur) as decimal(18, 2)) as margin_difference_eur,
    cast(
        case
            when net_sales_eur = 0 then null
            else round((net_sales_eur - cost_of_sales_eur) / net_sales_eur, 4)
        end as decimal(9, 4)
    ) as margin_pct
from {{ ref('stg_sales') }}
