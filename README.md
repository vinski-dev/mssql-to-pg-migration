# SQL Server (`SalesOps_Legacy`) to PostgreSQL 16 (`salesops_pg`) Migration & Parity Pipeline

An automated, repeatable database migration lab demonstrating end-to-end schema conversion, `CITEXT` collation parity, bulk data ingestion, identity sequence synchronization, PL/pgSQL routine/trigger translation, and automated 5-gate cross-engine verification between **Microsoft SQL Server** and **PostgreSQL 16**.

---

## Architecture & Migration Pipeline

The repository separates schema migration, historical data loading, programmable object deployment, and verification into deterministic, idempotent stages orchestrated by `scripts/deploy_and_verify.ps1`:

1. **Target Database Rebuild (`psql`)** — Terminates active sessions (`DROP DATABASE ... WITH (FORCE)`) and creates a clean `salesops_pg` instance.
2. **Schema, Extensions & DDL Deployment (`02_pg_ddl/`)** — Enables the `citext` extension, provisions `sales` and `audit` schemas, and creates normalized `snake_case` tables, foreign keys, indexes, and stored generated columns.
3. **Historical Bulk Ingestion (`03_data_load/`)** — Streams source records from `SalesOps_Legacy` using `pgloader` (via Docker) when the daemon is active, falling back automatically to a zero-Docker `pyodbc` + `psycopg` bulk loader (`load_via_python.py`) with `session_replication_role = 'replica'` and `OVERRIDING SYSTEM VALUE`.
4. **Sequence Synchronization (`03_data_load/02_reset_sequences.sql`)** — Re-aligns `GENERATED ALWAYS AS IDENTITY` sequences (`customer_id`, `order_id`, `log_id`) against `MAX(id)` post-load.
5. **Programmability Deployment (`04_pg_programmability/`)** — Deploys row-level PL/pgSQL triggers and table-returning functions *after* bulk ingestion completes so historical records do not trigger false audit entries.
6. **5-Gate Automated Parity Suite (`05_validation/validate_salesops_parity.py`)** — Connects to both engines concurrently, executes behavioral and collation assertions inside rolled-back transactions, and enforces a strict pass/fail exit gate.

---

## Key T-SQL to PostgreSQL 16 Translations

| Construct | SQL Server (`SalesOps_Legacy`) | PostgreSQL 16 (`salesops_pg`) | Rationale |
| :--- | :--- | :--- | :--- |
| **Identifiers** | `[Sales].[Customers]`, `OrderID` | `sales.customers`, `order_id` | Eliminates case-folding friction by standardizing on unquoted `snake_case`. |
| **Case-Insensitive Strings** | `NVARCHAR(150)` (default `CI` collation) | `CITEXT` + `CHECK (LENGTH(email) <= 150)` | Preserves SQL Server case-insensitive uniqueness and lookup semantics without `LOWER()` index workarounds. |
| **Currency** | `MONEY` | `NUMERIC(19, 4)` | Preserves exact 4-decimal precision without PostgreSQL `lc_monetary` locale sensitivity. |
| **Timestamps** | `DATETIME2(3)` / `SYSUTCDATETIME()` | `TIMESTAMPTZ(3)` / `CURRENT_TIMESTAMP` | Stores UTC-aware timestamps cleanly across client sessions. |
| **Surrogate Keys** | `INT IDENTITY(1000,1)` | `INTEGER GENERATED ALWAYS AS IDENTITY (START WITH 1000)` | SQL-standard identity columns; paired with post-load `setval()` synchronization. |
| **UUIDs** | `UNIQUEIDENTIFIER` / `NEWID()` | `UUID` / `gen_random_uuid()` | Native RFC 4122 UUID support without external extensions. |
| **Computed Columns** | `AS (ROUND(SubTotal * 0.12, 2)) PERSISTED` | `NUMERIC(12, 2) GENERATED ALWAYS AS (ROUND(sub_total * 0.12, 2)) STORED` | Declares explicit target type and materializes values on write. |
| **DML Triggers** | Statement-level `AFTER UPDATE` joining `inserted` & `deleted` | Row-level `AFTER UPDATE OF status` with `WHEN (OLD.status IS DISTINCT FROM NEW.status)` | Avoids firing on unrelated column updates or no-op writes. |
| **Stored Procedures** | `usp_PlaceOrder` returning rows via `SELECT` + `SCOPE_IDENTITY()` | `sales.usp_place_order(...) RETURNS TABLE` using `INSERT ... RETURNING` | Maps result-set procedures to set-returning PL/pgSQL functions with `ERRCODE` (`P0001`/`P0002`). |

---

## Architecture & Repository Layout

```text
mssql-to-pg-migration/
├── .github/workflows/
│   └── parity_ci.yml                  # Stage 1: Ruff + SQLFluff lint | Stage 2: 6-Gate Parity CI
├── 01_source_extract/
│   └── salesops_legacy.sql            # Source SQL Server 2022 schema, triggers, stored proc & seed data
├── 02_pg_ddl/
│   └── 01_salesops_tables.sql         # Target PostgreSQL 16 DDL (CITEXT, GENERATED STORED, IDENTITY)
├── 03_data_load/
│   ├── 01_salesops.load               # Declarative dimitri/pgloader configuration (COPY streaming)
│   ├── 02_reset_sequences.sql         # Post-load IDENTITY sequence alignment (setval)
│   └── load_via_python.py             # Deterministic ODBC -> psycopg3 ingestion fallback
├── 04_pg_programmability/
│   ├── 01_trg_orders_status_audit.sql # Row-level AFTER UPDATE OF status trigger + PL/pgSQL function
│   └── 02_usp_place_order.sql         # Set-returning PL/pgSQL function mirroring Sales.usp_PlaceOrder
├── 05_validation/
│   └── validate_salesops_parity.py    # 6-gate cross-engine parity verification script
├── scripts/
│   └── deploy_and_verify.ps1          # One-command local rebuild, load, deploy & parity orchestrator
├── .sqlfluff                          # PostgreSQL dialect SQLFluff linting configuration
├── .env.example                       # Environment variable template for local execution
└── requirements.txt                   # Python dependencies (pyodbc, psycopg, pandas, ruff, sqlfluff)