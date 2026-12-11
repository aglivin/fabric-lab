select order_id, net_sales_eur, cost_of_sales_eur, material_margin_eur, margin_difference_eur
from {{ ref('int_sales_margin') }}
where abs(margin_difference_eur) > {{ var('margin_tolerance_eur') }}
