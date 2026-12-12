WITH reader_groups AS (
    SELECT DISTINCT dp.principal_id, dp.name
    FROM sys.database_permissions AS p
    JOIN sys.database_principals AS dp ON dp.principal_id = p.grantee_principal_id
    JOIN sys.objects AS o ON o.object_id = p.major_id
    JOIN sys.schemas AS s ON s.schema_id = o.schema_id
    WHERE p.class = 1
      AND p.state IN ('G', 'W')
      AND p.permission_name = 'SELECT'
      AND s.name = 'dbo'
      AND o.name LIKE 'V[_]%'
)
SELECT g.name AS principal_name, 'schema sec is readable' AS failure
FROM reader_groups AS g
WHERE NOT EXISTS (
    SELECT 1
    FROM sys.database_permissions AS p
    JOIN sys.schemas AS s ON s.schema_id = p.major_id
    WHERE p.class = 3
      AND p.state = 'D'
      AND p.permission_name = 'SELECT'
      AND s.name = 'sec'
      AND p.grantee_principal_id = g.principal_id
);
