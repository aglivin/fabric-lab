IF SCHEMA_ID('test_app') IS NULL
    EXEC('CREATE SCHEMA test_app AUTHORIZATION dbo');
GO

CREATE OR ALTER PROCEDURE test_app.test_new_request_defaults_to_pending
AS
BEGIN
    SET NOCOUNT ON;
    INSERT INTO app.access_request (upn, user_group) VALUES (N'defaults@lab.test', N'g-viewers');
    IF NOT EXISTS (
        SELECT 1 FROM app.access_request
        WHERE request_id = SCOPE_IDENTITY() AND status = N'pending' AND requested_at IS NOT NULL AND approver_upn IS NULL
    )
        THROW 50001, 'new access_request is not pending with requested_at set', 1;
END;
GO

CREATE OR ALTER PROCEDURE test_app.test_status_check_rejects_unknown_status
AS
BEGIN
    SET NOCOUNT ON;
    DECLARE @error INT = 0;
    BEGIN TRY
        INSERT INTO app.access_request (upn, user_group, status) VALUES (N'check@lab.test', N'g-viewers', N'unknown');
    END TRY
    BEGIN CATCH
        SET @error = ERROR_NUMBER();
    END CATCH;
    IF @error <> 547
        THROW 50002, 'CK_access_request_status accepted a status outside pending/approved/rejected', 1;
END;
GO

CREATE OR ALTER PROCEDURE test_app.test_audit_log_requires_existing_request
AS
BEGIN
    SET NOCOUNT ON;
    DECLARE @error INT = 0;
    BEGIN TRY
        INSERT INTO app.audit_log (request_id, action, actor_upn) VALUES (-1, N'approve', N'fk@lab.test');
    END TRY
    BEGIN CATCH
        SET @error = ERROR_NUMBER();
    END CATCH;
    IF @error <> 547
        THROW 50003, 'FK_audit_log_request accepted an unknown request_id', 1;
END;
GO

CREATE OR ALTER PROCEDURE test_app.test_view_lists_only_approved_requests
AS
BEGIN
    SET NOCOUNT ON;
    INSERT INTO app.access_request (upn, user_group, status, approver_upn)
    VALUES (N'view.case@lab.test', N'g-sales-at', N'pending', NULL),
           (N'view.case@lab.test', N'g-sales-de', N'approved', N'approver@lab.test'),
           (N'view.case@lab.test', N'g-viewers', N'rejected', N'approver@lab.test');
    IF (SELECT COUNT(*) FROM app.v_approved_usergroups WHERE upn = N'view.case@lab.test') <> 1
       OR NOT EXISTS (
           SELECT 1 FROM app.v_approved_usergroups
           WHERE upn = N'view.case@lab.test' AND Usergroup = N'g-sales-de' AND approver_upn = N'approver@lab.test'
       )
        THROW 50004, 'v_approved_usergroups must return exactly the approved request', 1;
END;
GO

CREATE OR ALTER PROCEDURE test_app.run_all
AS
BEGIN
    SET NOCOUNT ON;
    SET XACT_ABORT OFF;
    DECLARE @results TABLE (test_name SYSNAME, failure NVARCHAR(4000));
    DECLARE @name SYSNAME, @message NVARCHAR(4000), @statement NVARCHAR(400), @count INT = 0;
    DECLARE tests CURSOR LOCAL FAST_FORWARD FOR
        SELECT name FROM sys.procedures
        WHERE schema_id = SCHEMA_ID('test_app') AND name LIKE 'test[_]%'
        ORDER BY name;
    OPEN tests;
    FETCH NEXT FROM tests INTO @name;
    WHILE @@FETCH_STATUS = 0
    BEGIN
        SET @count += 1;
        SET @message = NULL;
        SET @statement = N'EXEC test_app.' + QUOTENAME(@name);
        BEGIN TRANSACTION;
        BEGIN TRY
            EXEC sys.sp_executesql @statement;
        END TRY
        BEGIN CATCH
            SET @message = ERROR_MESSAGE();
        END CATCH;
        IF @@TRANCOUNT > 0
            ROLLBACK TRANSACTION;
        IF @message IS NOT NULL
            INSERT INTO @results (test_name, failure) VALUES (@name, @message);
        FETCH NEXT FROM tests INTO @name;
    END;
    CLOSE tests;
    DEALLOCATE tests;
    IF @count = 0
        INSERT INTO @results (test_name, failure) VALUES (N'run_all', N'no test_app.test_* procedures found');
    SELECT test_name, failure FROM @results;
END;
GO
