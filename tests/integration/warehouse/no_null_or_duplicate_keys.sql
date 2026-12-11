SELECT 'lh_gold.dbo.sales' AS table_name, 'order_id IS NULL' AS problem, COUNT_BIG(*) AS bad_rows
FROM lh_gold.dbo.sales WHERE order_id IS NULL HAVING COUNT_BIG(*) > 0
UNION ALL
SELECT 'lh_gold.dbo.sales', 'scope key IS NULL', COUNT_BIG(*)
FROM lh_gold.dbo.sales WHERE company_code IS NULL OR sales_org IS NULL OR sales_office IS NULL HAVING COUNT_BIG(*) > 0
UNION ALL
SELECT 'lh_gold.dbo.sales', 'duplicate order_id', COUNT_BIG(*)
FROM (SELECT order_id FROM lh_gold.dbo.sales GROUP BY order_id HAVING COUNT_BIG(*) > 1) AS d HAVING COUNT_BIG(*) > 0
UNION ALL
SELECT 'lh_gold.dbo.sales_agg', 'key IS NULL', COUNT_BIG(*)
FROM lh_gold.dbo.sales_agg WHERE order_month IS NULL OR company_code IS NULL HAVING COUNT_BIG(*) > 0
UNION ALL
SELECT 'lh_gold.dbo.dq_kpi', 'key IS NULL', COUNT_BIG(*)
FROM lh_gold.dbo.dq_kpi WHERE run_date IS NULL OR company_code IS NULL HAVING COUNT_BIG(*) > 0
UNION ALL
SELECT 'sec.user_directory', 'user_id or upn IS NULL', COUNT_BIG(*)
FROM sec.user_directory WHERE user_id IS NULL OR upn IS NULL HAVING COUNT_BIG(*) > 0
UNION ALL
SELECT 'sec.user_directory', 'duplicate upn', COUNT_BIG(*)
FROM (SELECT LOWER(upn) AS upn FROM sec.user_directory GROUP BY LOWER(upn) HAVING COUNT_BIG(*) > 1) AS d HAVING COUNT_BIG(*) > 0
UNION ALL
SELECT 'sec.TR_AUTH_PERMISSIONS', 'key IS NULL', COUNT_BIG(*)
FROM sec.TR_AUTH_PERMISSIONS WHERE [Permission-ID] IS NULL OR [User-ID] IS NULL OR [Restriction] IS NULL HAVING COUNT_BIG(*) > 0
UNION ALL
SELECT 'sec.TR_AUTH_PERMISSIONS', 'unknown operator or open BT range', COUNT_BIG(*)
FROM sec.TR_AUTH_PERMISSIONS
WHERE [Operator] NOT IN ('EQ', 'BT', 'CP') OR ([Operator] = 'BT' AND [Second Values] IS NULL)
HAVING COUNT_BIG(*) > 0;
