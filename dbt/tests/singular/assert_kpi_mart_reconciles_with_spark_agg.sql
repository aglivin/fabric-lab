with dbt_side as (
    select order_month, company_code, sales_org, sales_office, net_sales_eur, cost_of_sales_eur, material_margin_eur
    from {{ ref('mart_kpi_by_company') }}
),

spark_side as (
    select order_month, company_code, sales_org, sales_office, net_sales_eur, cost_of_sales_eur, material_margin_eur
    from {{ ref('stg_sales_agg') }}
)

select
    coalesce(d.order_month, s.order_month) as order_month,
    coalesce(d.company_code, s.company_code) as company_code,
    coalesce(d.sales_org, s.sales_org) as sales_org,
    coalesce(d.sales_office, s.sales_office) as sales_office,
    d.net_sales_eur as dbt_net_sales_eur,
    s.net_sales_eur as spark_net_sales_eur
from dbt_side as d
full outer join spark_side as s
    on s.order_month = d.order_month
    and s.company_code = d.company_code
    and s.sales_org = d.sales_org
    and s.sales_office = d.sales_office
where d.order_month is null
   or s.order_month is null
   or abs(d.net_sales_eur - s.net_sales_eur) > {{ var('margin_tolerance_eur') }}
   or abs(d.cost_of_sales_eur - s.cost_of_sales_eur) > {{ var('margin_tolerance_eur') }}
   or abs(d.material_margin_eur - s.material_margin_eur) > {{ var('margin_tolerance_eur') }}
