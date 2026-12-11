select
    order_month,
    company_code,
    sales_org,
    sales_office,
    cast(count(*) as int) as order_count,
    cast(sum(quantity_kg) as decimal(28, 3)) as quantity_kg,
    cast(sum(net_sales_eur) as decimal(28, 2)) as net_sales_eur,
    cast(sum(cost_of_sales_eur) as decimal(28, 2)) as cost_of_sales_eur,
    cast(sum(material_margin_eur) as decimal(28, 2)) as material_margin_eur,
    cast(
        case
            when sum(net_sales_eur) = 0 then null
            else round(sum(material_margin_eur) / sum(net_sales_eur), 4)
        end as decimal(9, 4)
    ) as margin_pct
from {{ ref('int_sales_margin') }}
group by order_month, company_code, sales_org, sales_office
