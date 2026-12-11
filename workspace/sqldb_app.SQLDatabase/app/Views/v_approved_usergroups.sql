CREATE VIEW [app].[v_approved_usergroups]
AS
SELECT [upn], [user_group] AS [Usergroup], [requested_at], [approver_upn]
FROM [app].[access_request]
WHERE [status] = 'approved';
GO
