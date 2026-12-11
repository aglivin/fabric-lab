select
    company_code,
    cast(left(company_code, 2) as varchar(2)) as country_code,
    cast(count(distinct sales_org) as int) as sales_org_count,
    cast(count(distinct sales_office) as int) as sales_office_count,
    min(order_date) as first_order_date,
    max(order_date) as last_order_date
from {{ ref('int_sales_margin') }}
group by company_code
