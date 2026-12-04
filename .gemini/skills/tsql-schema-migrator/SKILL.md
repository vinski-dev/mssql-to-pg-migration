---
name: tsql-schema-migrator
description: >-
  Convert SQL Server (T-SQL) schemas, tables, computed columns, identity columns,
  constraints, and indexes into PostgreSQL 16+ DDL in 02_pg_ddl/. Use when
  migrating or updating table definitions from 01_source_extract/ to 02_pg_ddl/.
---

# T-SQL to PostgreSQL Schema Migrator

Converts raw SQL Server DDL (`01_source_extract/`) into PostgreSQL 16+ DDL (`02_pg_ddl/`).

## Inputs & Outputs

- **Input:** T-SQL DDL files in `01_source_extract/` (schemas, `CREATE TABLE`, constraints, indexes).
- **Output:** PostgreSQL 16+ DDL scripts in `02_pg_ddl/` and sequence-reset SQL in `03_data_load/` when `IDENTITY` columns are present.

## Conversion Rules

1. **Identifiers & Naming:**
   - Remove `[brackets]`; normalize all unquoted PostgreSQL identifiers (schemas, tables, columns, constraints, indexes) to lowercase `snake_case`.
   - Prefix constraints consistently: `pk_<table>`, `uq_<table>_<col>`, `fk_<table>_<col>`, `ck_<table>_<rule>`, and indexes `idx_<table>_<col>`.

2. **Data Type Mapping:**
   - `INT IDENTITY(s, i)` -> `INTEGER GENERATED ALWAYS AS IDENTITY (START WITH <s> INCREMENT BY <i>)` (omit params when `(1,1)`).
   - `BIGINT IDENTITY(1,1)` -> `BIGINT GENERATED ALWAYS AS IDENTITY`.
   - `UNIQUEIDENTIFIER` -> `UUID` (`DEFAULT NEWID()` -> `DEFAULT gen_random_uuid()`).
   - `NVARCHAR(n)` / `VARCHAR(n)` -> `VARCHAR(n)` (`NVARCHAR(MAX)` / `VARCHAR(MAX)` -> `TEXT`).
   - `MONEY` -> `NUMERIC(19, 4)`; `SMALLMONEY` -> `NUMERIC(10, 4)`.
   - `DECIMAL(p, s)` / `NUMERIC(p, s)` -> `NUMERIC(p, s)`.
   - `DATETIME2(p)` / `DATETIMEOFFSET(p)` -> `TIMESTAMPTZ(p)` (`SYSUTCDATETIME()` -> `CURRENT_TIMESTAMP`).
   - `BIT` -> `BOOLEAN` (`0`/`1` defaults -> `FALSE`/`TRUE`).

3. **Computed Columns:**
   - `AS (<expr>) PERSISTED` -> `<type> GENERATED ALWAYS AS (<pg_expr>) STORED`.
   - Verify target precision/scale explicitly (e.g., `NUMERIC(12, 2)` for `ROUND(sub_total * 0.12, 2)`).

4. **Schemas, Constraints & Indexes:**
   - Emit `CREATE SCHEMA IF NOT EXISTS <schema>;` before tables.
   - Create explicit supporting indexes on foreign key columns (`CREATE INDEX idx_<table>_<col> ON <schema>.<table> (<col>);`).
   - Remove T-SQL batch separators (`GO`) and `USE [db]` statements; make scripts idempotent or clean for fresh database builds.

5. **Post-Load Sequence Reset:**
   - For every `GENERATED ALWAYS AS IDENTITY` column, ensure `03_data_load/02_reset_sequences.sql` runs `setval(pg_get_serial_sequence(...), COALESCE(MAX(id), ...))` after bulk loading.

## Verification

- Apply `02_pg_ddl/*.sql` to a clean PostgreSQL database (`psql -v ON_ERROR_STOP=1 -f ...`).
- Verify column count, types, nullability, defaults, and constraints match `01_source_extract/`.
