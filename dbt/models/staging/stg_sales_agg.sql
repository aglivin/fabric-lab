select
    order_month,
    cast(company_code as varchar(20)) as company_code,
    cast(sales_org as varchar(20)) as sales_org,
    cast(sales_office as varchar(20)) as sales_office,
    cast(quantity_kg as decimal(28, 3)) as quantity_kg,
    cast(net_sales_eur as decimal(28, 2)) as net_sales_eur,
    cast(cost_of_sales_eur as decimal(28, 2)) as cost_of_sales_eur,
    cast(material_margin_eur as decimal(28, 2)) as material_margin_eur
from {{ source('lh_gold', 'sales_agg') }}
