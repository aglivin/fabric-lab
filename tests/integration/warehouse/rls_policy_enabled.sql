WITH expected AS (
    SELECT 'sales' AS table_name
    UNION ALL SELECT 'sales_agg'
    UNION ALL SELECT 'dq_result'
    UNION ALL SELECT 'dq_kpi'
),
actual AS (
    SELECT OBJECT_NAME(pr.target_object_id) AS table_name
    FROM sys.security_policies AS p
    JOIN sys.security_predicates AS pr ON pr.object_id = p.object_id
    WHERE p.name = 'scope_policy'
      AND p.is_enabled = 1
      AND pr.predicate_type = 0
)
SELECT e.table_name, 'no enabled filter predicate of sec.scope_policy' AS failure
FROM expected AS e
WHERE NOT EXISTS (SELECT 1 FROM actual AS a WHERE a.table_name = e.table_name);
