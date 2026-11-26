/* 非破坏性登录功能升级：保留现有职工、社团、活动和报名数据。 */
USE ClubDB;
GO

IF COL_LENGTH(N'dbo.Employee', N'PasswordHash') IS NULL
BEGIN
    ALTER TABLE dbo.Employee ADD PasswordHash VARCHAR(255) NULL;
END;

IF COL_LENGTH(N'dbo.Employee', N'MustChangePassword') IS NULL
BEGIN
    ALTER TABLE dbo.Employee ADD MustChangePassword BIT NOT NULL
        CONSTRAINT DF_Employee_MustChangePassword DEFAULT (0);
END;
GO

IF EXISTS (
    SELECT 1 FROM sys.default_constraints
    WHERE name = N'DF_Employee_MustChangePassword' AND parent_object_id = OBJECT_ID(N'dbo.Employee')
)
BEGIN
    ALTER TABLE dbo.Employee DROP CONSTRAINT DF_Employee_MustChangePassword;
END;
ALTER TABLE dbo.Employee ADD CONSTRAINT DF_Employee_MustChangePassword
    DEFAULT (0) FOR MustChangePassword;
UPDATE dbo.Employee SET MustChangePassword = 0;
GO

/* PasswordHash 为 NULL 的职工首次使用默认密码 000000 登录后，
   应用会写入独立盐值的 PBKDF2 哈希，并直接进入所选工作台。 */
