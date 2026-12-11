SET NOCOUNT ON;

IF OBJECT_ID(N'dbo.orders', N'U') IS NOT NULL DROP TABLE dbo.orders;
IF OBJECT_ID(N'dbo.customers', N'U') IS NOT NULL DROP TABLE dbo.customers;

CREATE TABLE dbo.customers (
    customer_id   INT           NOT NULL CONSTRAINT pk_customers PRIMARY KEY,
    customer_name NVARCHAR(100) NOT NULL,
    country_code  CHAR(2)       NOT NULL,
    segment       NVARCHAR(20)  NOT NULL,
    created_at    DATE          NOT NULL
);

CREATE TABLE dbo.orders (
    order_id      INT           NOT NULL CONSTRAINT pk_orders PRIMARY KEY,
    customer_id   INT           NOT NULL CONSTRAINT fk_orders_customers REFERENCES dbo.customers (customer_id),
    order_date    DATE          NOT NULL,
    material_id   CHAR(6)       NOT NULL,
    quantity_kg   DECIMAL(10,1) NOT NULL,
    net_sales_eur DECIMAL(12,2) NOT NULL,
    status        NVARCHAR(20)  NOT NULL
);

WITH numbers AS (
    SELECT TOP (100) ROW_NUMBER() OVER (ORDER BY (SELECT NULL)) AS n
    FROM sys.all_objects
)
INSERT INTO dbo.customers (customer_id, customer_name, country_code, segment, created_at)
SELECT
    n,
    CONCAT(N'Synthetic Customer ', FORMAT(n, '000')),
    CHOOSE(n % 5 + 1, 'AT', 'DE', 'CH', 'IT', 'SI'),
    CHOOSE(n % 3 + 1, N'Retail', N'Wholesale', N'Industry'),
    DATEADD(DAY, n * 7, CAST('2022-01-01' AS DATE))
FROM numbers;

WITH numbers AS (
    SELECT TOP (900) ROW_NUMBER() OVER (ORDER BY (SELECT NULL)) AS n
    FROM sys.all_objects a CROSS JOIN sys.all_objects b
)
INSERT INTO dbo.orders (order_id, customer_id, order_date, material_id, quantity_kg, net_sales_eur, status)
SELECT
    n,
    (n * 37) % 100 + 1,
    DATEADD(DAY, n % 365, CAST('2024-01-01' AS DATE)),
    CONCAT('M', FORMAT((n * 13) % 200 + 1, '00000')),
    CAST(10 + (n * 53) % 1990 AS DECIMAL(10,1)),
    CAST((10 + (n * 53) % 1990) * (7.5 + (n % 9) * 0.35) AS DECIMAL(12,2)),
    CHOOSE(n % 4 + 1, N'Open', N'Shipped', N'Invoiced', N'Invoiced')
FROM numbers;

SELECT
    (SELECT COUNT(*) FROM dbo.customers) AS customers,
    (SELECT COUNT(*) FROM dbo.orders) AS orders;
