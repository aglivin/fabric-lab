ALTER TABLE dbo.sales
    ALTER COLUMN customer_id ADD MASKED WITH (FUNCTION = 'partial(1, "XXXX", 2)');
GO

GRANT UNMASK TO [g-controlling-all];
GRANT UNMASK TO [g-dq-stewards];
GO
