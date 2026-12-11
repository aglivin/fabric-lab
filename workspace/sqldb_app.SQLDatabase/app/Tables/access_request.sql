CREATE TABLE [app].[access_request]
(
    [request_id] INT IDENTITY(1, 1) NOT NULL,
    [upn] NVARCHAR(256) NOT NULL,
    [user_group] NVARCHAR(128) NOT NULL,
    [requested_at] DATETIME2(0) NOT NULL CONSTRAINT [DF_access_request_requested_at] DEFAULT (SYSUTCDATETIME()),
    [status] NVARCHAR(16) NOT NULL CONSTRAINT [DF_access_request_status] DEFAULT ('pending'),
    [approver_upn] NVARCHAR(256) NULL,
    CONSTRAINT [PK_access_request] PRIMARY KEY CLUSTERED ([request_id]),
    CONSTRAINT [CK_access_request_status] CHECK ([status] IN ('pending', 'approved', 'rejected'))
);
GO
