WITH expected_denies AS (
    SELECT 'g-sales-de' AS principal_name, 'sales' AS object_name, 'cost_of_sales_eur' AS column_name
    UNION ALL SELECT 'g-viewers', 'sales', 'cost_of_sales_eur'
    UNION ALL SELECT 'g-viewers', 'sales', 'material_margin_eur'
    UNION ALL SELECT 'g-dq-stewards', 'sales', 'cost_of_sales_eur'
    UNION ALL SELECT 'g-dq-stewards', 'V_SALES', 'material_margin_eur'
),
actual_denies AS (
    SELECT dp.name AS principal_name, o.name AS object_name, c.name AS column_name
    FROM sys.database_permissions AS p
    JOIN sys.database_principals AS dp ON dp.principal_id = p.grantee_principal_id
    JOIN sys.objects AS o ON o.object_id = p.major_id
    JOIN sys.columns AS c ON c.object_id = p.major_id AND (p.minor_id = 0 OR c.column_id = p.minor_id)
    WHERE p.class = 1
      AND p.state = 'D'
      AND p.permission_name = 'SELECT'
)
SELECT e.principal_name, e.object_name, e.column_name, 'column-level DENY SELECT missing' AS failure
FROM expected_denies AS e
WHERE NOT EXISTS (
    SELECT 1 FROM actual_denies AS a
    WHERE a.principal_name = e.principal_name AND a.object_name = e.object_name AND a.column_name = e.column_name
)
UNION ALL
SELECT NULL, 'sales', 'customer_id', 'dynamic data mask missing'
WHERE NOT EXISTS (
    SELECT 1 FROM sys.masked_columns AS m
    WHERE m.object_id = OBJECT_ID('dbo.sales') AND m.name = 'customer_id' AND m.is_masked = 1
);
