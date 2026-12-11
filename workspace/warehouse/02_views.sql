CREATE OR ALTER VIEW dbo.V_SALES AS
SELECT order_id, order_date, company_code, sales_org, sales_office, customer_id, material_id,
       quantity_kg, net_sales_eur, cost_of_sales_eur, material_margin_eur
FROM dbo.sales;
GO

CREATE OR ALTER VIEW dbo.V_SALES_AGG AS
SELECT order_month, company_code, sales_org, sales_office, quantity_kg, net_sales_eur,
       cost_of_sales_eur, material_margin_eur
FROM dbo.sales_agg;
GO

CREATE OR ALTER VIEW dbo.V_DQ_RESULT AS
SELECT r.run_date, r.rule_id, q.rule_type, q.field, q.owner_group, r.company_code,
       r.records_checked, r.records_failed
FROM dbo.dq_result AS r
JOIN dbo.dq_rule AS q ON q.rule_id = r.rule_id;
GO

CREATE OR ALTER VIEW dbo.V_DQ_KPI AS
SELECT run_date, company_code, rule_type, records_checked, records_failed, pass_rate
FROM dbo.dq_kpi;
GO
