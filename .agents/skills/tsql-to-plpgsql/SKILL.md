---
name: tsql-to-plpgsql
description: >-
  Convert SQL Server (T-SQL) views, triggers, functions, and stored procedures
  into PostgreSQL 16+ views, trigger functions, and PL/pgSQL routines in
  04_pg_programmability/. Use when migrating or updating programmability objects.
---

# T-SQL to PL/pgSQL Migrator

Converts SQL Server views, triggers, and stored procedures (`01_source_extract/`) into PostgreSQL 16+ objects (`04_pg_programmability/`).

## Inputs & Outputs

- **Input:** T-SQL `CREATE VIEW`, `CREATE TRIGGER`, `CREATE PROCEDURE`, `CREATE FUNCTION` definitions in `01_source_extract/`.
- **Output:** PostgreSQL SQL/PL/pgSQL files in `04_pg_programmability/`, ordered by dependency (views -> trigger functions/triggers -> functions/procedures).

## Conversion Rules

1. **Identifiers & Parameters:**
   - Normalize all schema, object, column, and parameter names to lowercase `snake_case`.
   - Prefix input parameters with `p_` (e.g., `@CustomerID` -> `p_customer_id`) and local variables with `v_` (e.g., `@Limit` -> `v_limit`) to avoid column-name ambiguity in PL/pgSQL.

2. **Triggers (`AFTER INSERT/UPDATE/DELETE`):**
   - Split into two objects:
     1. A `RETURNS TRIGGER` function (`<schema>.fn_<trigger_name>()`).
     2. A `DROP TRIGGER IF EXISTS ...; CREATE TRIGGER ... FOR EACH ROW ... EXECUTE FUNCTION ...;` statement.
   - Translate `inserted` -> `NEW`, `deleted` -> `OLD`.
   - Translate `IF UPDATE(Col)` + `ISNULL(d.Col, '') <> ISNULL(i.Col, '')` into `AFTER UPDATE OF col ON ... FOR EACH ROW WHEN (OLD.col IS DISTINCT FROM NEW.col)`.

3. **Stored Procedures & Result-Returning Routines:**
   - If the T-SQL procedure returns a result set (`SELECT ...`), convert to `CREATE OR REPLACE FUNCTION ... RETURNS TABLE (...) LANGUAGE plpgsql` (or `SETOF <table_type>`).
   - If the procedure performs DML with no result set, use `CREATE OR REPLACE PROCEDURE ... LANGUAGE plpgsql` (or `RETURNS VOID`).
   - Replace `SCOPE_IDENTITY()` / `SELECT ... WHERE ID = SCOPE_IDENTITY()` with `INSERT INTO ... RETURNING ...` (`RETURN QUERY INSERT ... RETURNING ...`).

4. **Error Handling & Control Flow:**
   - Replace `THROW 50001, 'msg', 1;` with `RAISE EXCEPTION 'msg' USING ERRCODE = 'P0001';` (map `5000x` -> `'P000x'`).
   - Replace `ISNULL(a, b)` -> `COALESCE(a, b)`, `GETDATE()` / `SYSUTCDATETIME()` -> `CURRENT_TIMESTAMP`, `SET NOCOUNT ON;` -> remove.
   - Remove `GO` batch separators.

5. **Views:**
   - Convert to `CREATE OR REPLACE VIEW <schema>.<view_name> AS ...`, replacing T-SQL functions (`ISNULL`, `DATEADD`, `DATEDIFF`, `CONVERT`, `TOP n`) with PostgreSQL equivalents (`COALESCE`, `+ INTERVAL`, `AGE`/subtraction, `CAST`, `LIMIT n`).

## Verification

- Apply `04_pg_programmability/*.sql` with `psql -v ON_ERROR_STOP=1`.
- Exercise triggers and routines with `05_validation/test_salesops_pg.sql` and `05_validation/validate_salesops_parity.py`.
