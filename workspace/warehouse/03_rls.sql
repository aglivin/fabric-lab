DROP SECURITY POLICY IF EXISTS sec.scope_policy;
GO

CREATE OR ALTER FUNCTION sec.fn_scope(@company_code VARCHAR(20), @sales_org VARCHAR(20), @sales_office VARCHAR(20))
RETURNS TABLE
WITH SCHEMABINDING
AS
RETURN
SELECT 1 AS fn_result
FROM sec.user_directory AS ud
WHERE LOWER(ud.upn) = LOWER(USER_NAME())
  AND (
        EXISTS (
            SELECT 1
            FROM sec.TR_AUTH_PERMISSIONS_USER_USERGROUPS AS g
            WHERE g.[User] = ud.user_id
              AND g.[Usergroup] = 'g-controlling-all'
        )
     OR EXISTS (
            SELECT 1
            FROM sec.TR_AUTH_PERMISSIONS AS r
            WHERE r.[User-ID] = ud.user_id
              AND r.[Criterion] IN ('CompanyCode', 'SalesOrg', 'SalesOffice')
              AND (
                    NOT EXISTS (
                        SELECT 1 FROM sec.TR_AUTH_PERMISSIONS AS p
                        WHERE p.[User-ID] = r.[User-ID] AND p.[Restriction] = r.[Restriction]
                          AND p.[Criterion] = 'CompanyCode')
                 OR EXISTS (
                        SELECT 1 FROM sec.TR_AUTH_PERMISSIONS AS p
                        WHERE p.[User-ID] = r.[User-ID] AND p.[Restriction] = r.[Restriction]
                          AND p.[Criterion] = 'CompanyCode'
                          AND (   (p.[Operator] = 'EQ' AND @company_code = p.[First Value])
                               OR (p.[Operator] = 'BT' AND @company_code BETWEEN p.[First Value] AND p.[Second Values])
                               OR (p.[Operator] = 'CP' AND @company_code LIKE REPLACE(REPLACE(REPLACE(REPLACE(REPLACE(p.[First Value], '\', '\\'), '_', '\_'), '%', '\%'), '[', '\['), '*', '%') ESCAPE '\')))
                  )
              AND (
                    NOT EXISTS (
                        SELECT 1 FROM sec.TR_AUTH_PERMISSIONS AS p
                        WHERE p.[User-ID] = r.[User-ID] AND p.[Restriction] = r.[Restriction]
                          AND p.[Criterion] = 'SalesOrg')
                 OR EXISTS (
                        SELECT 1 FROM sec.TR_AUTH_PERMISSIONS AS p
                        WHERE p.[User-ID] = r.[User-ID] AND p.[Restriction] = r.[Restriction]
                          AND p.[Criterion] = 'SalesOrg'
                          AND (   (p.[Operator] = 'EQ' AND @sales_org = p.[First Value])
                               OR (p.[Operator] = 'BT' AND @sales_org BETWEEN p.[First Value] AND p.[Second Values])
                               OR (p.[Operator] = 'CP' AND @sales_org LIKE REPLACE(REPLACE(REPLACE(REPLACE(REPLACE(p.[First Value], '\', '\\'), '_', '\_'), '%', '\%'), '[', '\['), '*', '%') ESCAPE '\')))
                  )
              AND (
                    NOT EXISTS (
                        SELECT 1 FROM sec.TR_AUTH_PERMISSIONS AS p
                        WHERE p.[User-ID] = r.[User-ID] AND p.[Restriction] = r.[Restriction]
                          AND p.[Criterion] = 'SalesOffice')
                 OR EXISTS (
                        SELECT 1 FROM sec.TR_AUTH_PERMISSIONS AS p
                        WHERE p.[User-ID] = r.[User-ID] AND p.[Restriction] = r.[Restriction]
                          AND p.[Criterion] = 'SalesOffice'
                          AND (   (p.[Operator] = 'EQ' AND @sales_office = p.[First Value])
                               OR (p.[Operator] = 'BT' AND @sales_office BETWEEN p.[First Value] AND p.[Second Values])
                               OR (p.[Operator] = 'CP' AND @sales_office LIKE REPLACE(REPLACE(REPLACE(REPLACE(REPLACE(p.[First Value], '\', '\\'), '_', '\_'), '%', '\%'), '[', '\['), '*', '%') ESCAPE '\')))
                  )
        )
      );
GO

CREATE SECURITY POLICY sec.scope_policy
    ADD FILTER PREDICATE sec.fn_scope(company_code, sales_org, sales_office) ON dbo.sales,
    ADD FILTER PREDICATE sec.fn_scope(company_code, sales_org, sales_office) ON dbo.sales_agg,
    ADD FILTER PREDICATE sec.fn_scope(company_code, NULL, NULL) ON dbo.dq_result,
    ADD FILTER PREDICATE sec.fn_scope(company_code, NULL, NULL) ON dbo.dq_kpi
    WITH (STATE = ON);
GO
