select
    cast(order_id as varchar(20)) as order_id,
    order_date,
    cast(company_code as varchar(20)) as company_code,
    cast(sales_org as varchar(20)) as sales_org,
    cast(sales_office as varchar(20)) as sales_office,
    cast(customer_id as varchar(20)) as customer_id,
    cast(material_id as varchar(20)) as material_id,
    cast(quantity_kg as decimal(18, 3)) as quantity_kg,
    cast(net_sales_eur as decimal(18, 2)) as net_sales_eur,
    cast(cost_of_sales_eur as decimal(18, 2)) as cost_of_sales_eur,
    cast(material_margin_eur as decimal(18, 2)) as material_margin_eur
from {{ source('lh_gold', 'sales') }}
