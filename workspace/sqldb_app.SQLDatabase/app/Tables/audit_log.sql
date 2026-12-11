CREATE TABLE [app].[audit_log]
(
    [audit_id] BIGINT IDENTITY(1, 1) NOT NULL,
    [request_id] INT NOT NULL,
    [action] NVARCHAR(32) NOT NULL,
    [actor_upn] NVARCHAR(256) NOT NULL,
    [old_status] NVARCHAR(16) NULL,
    [new_status] NVARCHAR(16) NULL,
    [logged_at] DATETIME2(0) NOT NULL CONSTRAINT [DF_audit_log_logged_at] DEFAULT (SYSUTCDATETIME()),
    CONSTRAINT [PK_audit_log] PRIMARY KEY CLUSTERED ([audit_id]),
    CONSTRAINT [FK_audit_log_request] FOREIGN KEY ([request_id]) REFERENCES [app].[access_request] ([request_id])
);
GO
