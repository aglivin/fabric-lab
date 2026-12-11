WITH runner AS (
    SELECT COUNT(*) AS mapped_rows
    FROM sec.user_directory
    WHERE LOWER(upn) = LOWER(USER_NAME())
),
visible AS (
    SELECT 'dbo.sales' AS object_name, COUNT_BIG(*) AS visible_rows FROM dbo.sales
    UNION ALL SELECT 'dbo.sales_agg', COUNT_BIG(*) FROM dbo.sales_agg
    UNION ALL SELECT 'dbo.dq_result', COUNT_BIG(*) FROM dbo.dq_result
    UNION ALL SELECT 'dbo.dq_kpi', COUNT_BIG(*) FROM dbo.dq_kpi
    UNION ALL SELECT 'dbo.V_SALES', COUNT_BIG(*) FROM dbo.V_SALES
    UNION ALL SELECT 'dbo.V_SALES_AGG', COUNT_BIG(*) FROM dbo.V_SALES_AGG
    UNION ALL SELECT 'dbo.V_DQ_KPI', COUNT_BIG(*) FROM dbo.V_DQ_KPI
)
SELECT USER_NAME() AS runner, 'runner identity is mapped in sec.user_directory; run this check as an unmapped identity' AS failure,
       CAST(NULL AS VARCHAR(30)) AS object_name, CAST(NULL AS BIGINT) AS visible_rows
FROM runner
WHERE mapped_rows > 0
UNION ALL
SELECT USER_NAME(), 'unmapped identity sees rows', v.object_name, v.visible_rows
FROM visible AS v
CROSS JOIN runner AS r
WHERE r.mapped_rows = 0
  AND v.visible_rows > 0;
