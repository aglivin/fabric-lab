WITH runner AS (
    SELECT CASE
               WHEN EXISTS (
                   SELECT 1
                   FROM sec.user_directory AS ud
                   JOIN sec.TR_AUTH_PERMISSIONS_USER_USERGROUPS AS g ON g.[User] = ud.user_id
                   WHERE LOWER(ud.upn) = LOWER(USER_NAME())
                     AND g.[Usergroup] = 'g-controlling-all'
               ) THEN 'all'
               WHEN NOT EXISTS (
                   SELECT 1 FROM sec.user_directory AS ud WHERE LOWER(ud.upn) = LOWER(USER_NAME())
               ) THEN 'none'
               ELSE 'partial'
           END AS visibility
),
counts AS (
    SELECT 'sales' AS table_name, 1 AS has_rls,
           (SELECT COUNT_BIG(*) FROM dbo.sales) AS warehouse_rows,
           (SELECT COUNT_BIG(*) FROM lh_gold.dbo.sales) AS lakehouse_rows
    UNION ALL
    SELECT 'sales_agg', 1, (SELECT COUNT_BIG(*) FROM dbo.sales_agg), (SELECT COUNT_BIG(*) FROM lh_gold.dbo.sales_agg)
    UNION ALL
    SELECT 'dq_result', 1, (SELECT COUNT_BIG(*) FROM dbo.dq_result), (SELECT COUNT_BIG(*) FROM lh_gold.dbo.dq_result)
    UNION ALL
    SELECT 'dq_kpi', 1, (SELECT COUNT_BIG(*) FROM dbo.dq_kpi), (SELECT COUNT_BIG(*) FROM lh_gold.dbo.dq_kpi)
    UNION ALL
    SELECT 'dq_rule', 0, (SELECT COUNT_BIG(*) FROM dbo.dq_rule), (SELECT COUNT_BIG(*) FROM lh_gold.dbo.dq_rule)
    UNION ALL
    SELECT 'TR_AUTH_PERMISSIONS', 0,
           (SELECT COUNT_BIG(*) FROM sec.TR_AUTH_PERMISSIONS),
           (SELECT COUNT_BIG(*) FROM lh_gold.dbo.tr_auth_permissions)
    UNION ALL
    SELECT 'TR_AUTH_PERMISSIONS_FACT_VIEW', 0,
           (SELECT COUNT_BIG(*) FROM sec.TR_AUTH_PERMISSIONS_FACT_VIEW),
           (SELECT COUNT_BIG(*) FROM lh_gold.dbo.tr_auth_permissions_fact_view)
    UNION ALL
    SELECT 'TR_AUTH_PERMISSIONS_USER_USERGROUPS', 0,
           (SELECT COUNT_BIG(*) FROM sec.TR_AUTH_PERMISSIONS_USER_USERGROUPS),
           (SELECT COUNT_BIG(*) FROM lh_gold.dbo.tr_auth_permissions_user_usergroups)
    UNION ALL
    SELECT 'user_directory', 0, (SELECT COUNT_BIG(*) FROM sec.user_directory), (SELECT COUNT_BIG(*) FROM lh_gold.dbo.user_directory)
)
SELECT c.table_name, r.visibility, c.warehouse_rows, c.lakehouse_rows
FROM counts AS c
CROSS JOIN runner AS r
WHERE (c.has_rls = 0 AND c.warehouse_rows <> c.lakehouse_rows)
   OR (c.has_rls = 1 AND r.visibility = 'all' AND c.warehouse_rows <> c.lakehouse_rows)
   OR (c.has_rls = 1 AND r.visibility = 'none' AND c.warehouse_rows <> 0)
   OR (c.lakehouse_rows = 0);
