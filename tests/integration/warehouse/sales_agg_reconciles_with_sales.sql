WITH detail AS (
    SELECT company_code, SUM(net_sales_eur) AS net_sales_eur, SUM(quantity_kg) AS quantity_kg
    FROM lh_gold.dbo.sales
    GROUP BY company_code
),
agg_totals AS (
    SELECT company_code, SUM(net_sales_eur) AS net_sales_eur, SUM(quantity_kg) AS quantity_kg
    FROM lh_gold.dbo.sales_agg
    GROUP BY company_code
)
SELECT COALESCE(d.company_code, a.company_code) AS company_code,
       d.net_sales_eur AS sales_net, a.net_sales_eur AS sales_agg_net,
       d.quantity_kg AS sales_kg, a.quantity_kg AS sales_agg_kg
FROM detail AS d
FULL OUTER JOIN agg_totals AS a ON a.company_code = d.company_code
WHERE d.company_code IS NULL
   OR a.company_code IS NULL
   OR d.net_sales_eur <> a.net_sales_eur
   OR d.quantity_kg <> a.quantity_kg;
