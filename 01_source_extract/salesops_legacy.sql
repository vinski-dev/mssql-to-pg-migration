SET ANSI_NULLS ON;
GO

SET QUOTED_IDENTIFIER ON;
GO

SET ANSI_PADDING ON;
GO

SET ANSI_WARNINGS ON;
GO

SET CONCAT_NULL_YIELDS_NULL ON;
GO

SET ARITHABORT ON;
GO

SET NUMERIC_ROUNDABORT OFF;
GO

USE master;
GO

IF DB_ID(N'SalesOps_Legacy') IS NOT NULL
BEGIN
    ALTER DATABASE [SalesOps_Legacy] SET SINGLE_USER WITH ROLLBACK IMMEDIATE;
    DROP DATABASE [SalesOps_Legacy];
END;
GO

CREATE DATABASE [SalesOps_Legacy];
GO

USE [SalesOps_Legacy];
GO

CREATE SCHEMA [Sales];
GO
CREATE SCHEMA [Audit];
GO

CREATE TABLE [Sales].[Customers] (
    CustomerID   INT IDENTITY(1,1) NOT NULL CONSTRAINT PK_Customers PRIMARY KEY,
    CustomerUUID UNIQUEIDENTIFIER NOT NULL CONSTRAINT DF_Customers_UUID DEFAULT NEWID(),
    FullName     NVARCHAR(120) NOT NULL,
    Email        NVARCHAR(150) NOT NULL CONSTRAINT UQ_Customers_Email UNIQUE,
    CreditLimit  MONEY NOT NULL CONSTRAINT DF_Customers_CreditLimit DEFAULT (5000.00),
    CreatedAt    DATETIME2(3) NOT NULL CONSTRAINT DF_Customers_CreatedAt DEFAULT SYSUTCDATETIME()
);
GO

CREATE TABLE [Sales].[Orders] (
    OrderID    INT IDENTITY(1000,1) NOT NULL CONSTRAINT PK_Orders PRIMARY KEY,
    CustomerID INT NOT NULL CONSTRAINT FK_Orders_Customers FOREIGN KEY REFERENCES [Sales].[Customers](CustomerID),
    OrderDate  DATETIME2(3) NOT NULL CONSTRAINT DF_Orders_OrderDate DEFAULT SYSUTCDATETIME(),
    SubTotal   DECIMAL(12, 2) NOT NULL,
    TaxAmount  AS (ROUND(SubTotal * 0.12, 2)) PERSISTED,
    Status     VARCHAR(20) NOT NULL CONSTRAINT DF_Orders_Status DEFAULT ('PENDING')
);
GO

CREATE INDEX IX_Orders_CustomerID ON [Sales].[Orders](CustomerID);
GO

CREATE TABLE [Audit].[OrderStatusLog] (
    LogID      BIGINT IDENTITY(1,1) NOT NULL CONSTRAINT PK_OrderStatusLog PRIMARY KEY,
    OrderID    INT NOT NULL,
    OldStatus  VARCHAR(20) NULL,
    NewStatus  VARCHAR(20) NOT NULL,
    ChangedAt  DATETIME2(3) NOT NULL CONSTRAINT DF_OrderStatusLog_ChangedAt DEFAULT SYSUTCDATETIME()
);
GO

CREATE OR ALTER TRIGGER [Sales].[trg_Orders_StatusAudit]
ON [Sales].[Orders]
AFTER UPDATE
AS
BEGIN
    SET NOCOUNT ON;

    IF NOT UPDATE(Status)
        RETURN;

    INSERT INTO [Audit].[OrderStatusLog] (OrderID, OldStatus, NewStatus)
    SELECT
        i.OrderID,
        d.Status,
        i.Status
    FROM inserted i
    INNER JOIN deleted d ON i.OrderID = d.OrderID
    WHERE ISNULL(d.Status, '') <> ISNULL(i.Status, '');
END;
GO

CREATE OR ALTER PROCEDURE [Sales].[usp_PlaceOrder]
    @CustomerID INT,
    @SubTotal   DECIMAL(12, 2)
AS
BEGIN
    SET NOCOUNT ON;

    DECLARE @Limit MONEY;
    SELECT @Limit = CreditLimit
      FROM [Sales].[Customers]
     WHERE CustomerID = @CustomerID;

    IF @Limit IS NULL
        THROW 50001, 'Customer does not exist.', 1;

    IF @SubTotal > @Limit
        THROW 50002, 'Order exceeds customer credit limit.', 1;

    INSERT INTO [Sales].[Orders] (CustomerID, SubTotal, Status)
    VALUES (@CustomerID, @SubTotal, 'CONFIRMED');

    SELECT
        OrderID,
        CustomerID,
        SubTotal,
        TaxAmount,
        Status,
        OrderDate
    FROM [Sales].[Orders]
    WHERE OrderID = SCOPE_IDENTITY();
END;
GO

-- Seed baseline test records
INSERT INTO [Sales].[Customers] (FullName, Email, CreditLimit)
VALUES
    (N'Maria Santos', N'maria@example.com', 10000.00),
    (N'Juan Dela Cruz', N'juan@example.com', 2500.00);

EXEC [Sales].[usp_PlaceOrder] @CustomerID = 1, @SubTotal = 2500.00;
GO