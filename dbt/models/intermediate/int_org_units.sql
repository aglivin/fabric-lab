select distinct
    company_code,
    sales_org,
    sales_office
from {{ ref('stg_sales') }}
