DROP SECURITY POLICY IF EXISTS sec.scope_policy;
DROP FUNCTION IF EXISTS sec.fn_scope;
GO

DROP TABLE IF EXISTS dbo.sales;
CREATE TABLE dbo.sales AS
SELECT order_id, order_date, company_code, sales_org, sales_office, customer_id, material_id,
       quantity_kg, net_sales_eur, cost_of_sales_eur, material_margin_eur
FROM lh_gold.dbo.sales;
GO

DROP TABLE IF EXISTS dbo.sales_agg;
CREATE TABLE dbo.sales_agg AS
SELECT order_month, company_code, sales_org, sales_office, quantity_kg, net_sales_eur,
       cost_of_sales_eur, material_margin_eur
FROM lh_gold.dbo.sales_agg;
GO

DROP TABLE IF EXISTS dbo.dq_result;
CREATE TABLE dbo.dq_result AS
SELECT run_date, rule_id, company_code, records_checked, records_failed
FROM lh_gold.dbo.dq_result;
GO

DROP TABLE IF EXISTS dbo.dq_kpi;
CREATE TABLE dbo.dq_kpi AS
SELECT run_date, company_code, rule_type, records_checked, records_failed, pass_rate
FROM lh_gold.dbo.dq_kpi;
GO

DROP TABLE IF EXISTS dbo.dq_rule;
CREATE TABLE dbo.dq_rule AS
SELECT rule_id, asset_id, rule_type, field, description, owner_group
FROM lh_gold.dbo.dq_rule;
GO

DROP TABLE IF EXISTS sec.TR_AUTH_PERMISSIONS;
CREATE TABLE sec.TR_AUTH_PERMISSIONS AS
SELECT [Permission-ID], [User-ID], [Restriction], [Criterion], [Operator], [First Value],
       [Second Values], [Comment]
FROM lh_gold.dbo.tr_auth_permissions;
GO

DROP TABLE IF EXISTS sec.TR_AUTH_PERMISSIONS_FACT_VIEW;
CREATE TABLE sec.TR_AUTH_PERMISSIONS_FACT_VIEW AS
SELECT [Usergroup], [FactView], [Comment]
FROM lh_gold.dbo.tr_auth_permissions_fact_view;
GO

DROP TABLE IF EXISTS sec.TR_AUTH_PERMISSIONS_USER_USERGROUPS;
CREATE TABLE sec.TR_AUTH_PERMISSIONS_USER_USERGROUPS AS
SELECT [User], [Usergroup]
FROM lh_gold.dbo.tr_auth_permissions_user_usergroups;
GO

DROP TABLE IF EXISTS sec.user_directory;
CREATE TABLE sec.user_directory AS
SELECT user_id, upn
FROM lh_gold.dbo.user_directory;
GO
