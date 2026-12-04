import os
import re
from decimal import Decimal

import pandas as pd
import psycopg
import pyodbc
from dotenv import load_dotenv

load_dotenv()

# --- Connection Configuration ---
MSSQL_SERVER = os.getenv("MSSQL_SERVER", "localhost")
MSSQL_DB = os.getenv("MSSQL_DB", "SalesOps_Legacy")
MSSQL_USER = os.getenv("MSSQL_USER", "sa")
MSSQL_PASSWORD = os.getenv("MSSQL_PASSWORD", "StrongPassword123!")

PG_HOST = os.getenv("PG_HOST", "localhost")
PG_PORT = int(os.getenv("PG_PORT", "5432"))
PG_DB = os.getenv("PG_DB", "salesops_pg")
PG_USER = os.getenv("PG_USER", "postgres")
PG_PASSWORD = os.getenv("PG_PASSWORD", "postgres")

# (mssql_schema, mssql_table, pg_schema, pg_table)
TABLE_MAPPINGS = [
    ("Sales", "Customers", "sales", "customers"),
    ("Sales", "Orders", "sales", "orders"),
    ("Audit", "OrderStatusLog", "audit", "order_status_log"),
]


def get_mssql_conn() -> pyodbc.Connection:
    conn_str = (
        "DRIVER={ODBC Driver 18 for SQL Server};"
        f"SERVER={MSSQL_SERVER};"
        f"DATABASE={MSSQL_DB};"
        f"UID={MSSQL_USER};"
        f"PWD={MSSQL_PASSWORD};"
        "Encrypt=yes;"
        "TrustServerCertificate=yes;"
    )
    return pyodbc.connect(conn_str, autocommit=False)


def get_pg_conn() -> psycopg.Connection:
    return psycopg.connect(
        host=PG_HOST,
        port=PG_PORT,
        dbname=PG_DB,
        user=PG_USER,
        password=PG_PASSWORD,
        autocommit=False,
    )


def to_snake_case(name: str) -> str:
    s1 = re.sub(r"(.)([A-Z][a-z]+)", r"\1_\2", name)
    return re.sub(r"([a-z0-9])([A-Z])", r"\1_\2", s1).lower()


def normalize_df(
    df: pd.DataFrame,
    ignore_cols: set[str] | None = None,
) -> pd.DataFrame:
    """Normalize column names, Decimal types, and timestamps for cross-engine comparison."""
    df = df.copy()
    df.columns = [to_snake_case(col) for col in df.columns]

    if ignore_cols:
        df = df.drop(columns=[c for c in ignore_cols if c in df.columns])

    for col in df.columns:
        if df[col].apply(lambda x: isinstance(x, Decimal)).any():
            df[col] = df[col].astype(float).round(4)
        elif pd.api.types.is_datetime64_any_dtype(df[col]):
            df[col] = pd.to_datetime(df[col], utc=True).dt.floor("s")

    return df.reset_index(drop=True)


def check_row_counts(
    mssql_conn: pyodbc.Connection,
    pg_conn: psycopg.Connection,
) -> bool:
    print("=== 1. Table Row Count Parity ===")
    all_passed = True
    rows = []

    with mssql_conn.cursor() as ms_cur, pg_conn.cursor() as pg_cur:
        for ms_schema, ms_table, pg_schema, pg_table in TABLE_MAPPINGS:
            ms_cur.execute(f"SELECT COUNT(*) FROM [{ms_schema}].[{ms_table}];")
            ms_count = ms_cur.fetchone()[0]

            pg_cur.execute(f'SELECT COUNT(*) FROM "{pg_schema}"."{pg_table}";')
            pg_count = pg_cur.fetchone()[0]

            match = ms_count == pg_count
            if not match:
                all_passed = False

            rows.append(
                {
                    "mssql_table": f"{ms_schema}.{ms_table}",
                    "pg_table": f"{pg_schema}.{pg_table}",
                    "mssql_count": ms_count,
                    "pg_count": pg_count,
                    "status": "PASS" if match else "FAIL",
                }
            )

    summary_df = pd.DataFrame(rows)
    print(summary_df.to_string(index=False))
    print()
    return all_passed


def check_usp_place_order_valid(
    mssql_conn: pyodbc.Connection,
    pg_conn: psycopg.Connection,
) -> bool:
    print("=== 2. Routine Output Parity: usp_place_order (Valid Order) ===")
    customer_id = 1
    sub_total = Decimal("1250.50")

    try:
        with mssql_conn.cursor() as ms_cur:
            ms_cur.execute(
                "SET NOCOUNT ON; "
                "EXEC [Sales].[usp_PlaceOrder] @CustomerID = ?, @SubTotal = ?;",
                (customer_id, sub_total),
            )
            ms_cols = [desc[0] for desc in ms_cur.description]
            ms_data = [tuple(row) for row in ms_cur.fetchall()]
            ms_df = pd.DataFrame(ms_data, columns=ms_cols)

        with pg_conn.cursor() as pg_cur:
            pg_cur.execute(
                "SELECT * FROM sales.usp_place_order(%s, %s);",
                (customer_id, sub_total),
            )
            pg_cols = [desc[0] for desc in pg_cur.description]
            pg_data = pg_cur.fetchall()
            pg_df = pd.DataFrame(pg_data, columns=pg_cols)

        ms_norm = normalize_df(ms_df, ignore_cols={"order_date"})
        pg_norm = normalize_df(pg_df, ignore_cols={"order_date"})

        pd.testing.assert_frame_equal(ms_norm, pg_norm, check_dtype=False)
        print("PASS: Result sets match identically:")
        print(pg_norm.to_string(index=False))
        print()
        return True
    except AssertionError as exc:
        print(f"FAIL: Output mismatch detected:\n{exc}\n")
        return False
    finally:
        mssql_conn.rollback()
        pg_conn.rollback()


def check_usp_place_order_errors(
    mssql_conn: pyodbc.Connection,
    pg_conn: psycopg.Connection,
) -> bool:
    print("=== 3. Routine Error Parity: usp_place_order (Negative Cases) ===")
    test_cases = [
        ("Non-existent customer", 9999, Decimal("100.00"), "Customer does not exist."),
        (
            "Credit limit exceeded",
            2,
            Decimal("9999.00"),
            "Order exceeds customer credit limit.",
        ),
    ]
    all_passed = True

    for label, cust_id, amount, expected_msg in test_cases:
        ms_err = ""
        pg_err = ""

        try:
            with mssql_conn.cursor() as ms_cur:
                ms_cur.execute(
                    "SET NOCOUNT ON; "
                    "EXEC [Sales].[usp_PlaceOrder] @CustomerID = ?, @SubTotal = ?;",
                    (cust_id, amount),
                )
        except pyodbc.Error as exc:
            ms_err = str(exc)
        finally:
            mssql_conn.rollback()

        try:
            with pg_conn.cursor() as pg_cur:
                pg_cur.execute(
                    "SELECT * FROM sales.usp_place_order(%s, %s);",
                    (cust_id, amount),
                )
        except psycopg.Error as exc:
            pg_err = str(exc)
        finally:
            pg_conn.rollback()

        passed = (expected_msg in ms_err) and (expected_msg in pg_err)
        if not passed:
            all_passed = False
        print(f"[{'PASS' if passed else 'FAIL'}] {label}: expected '{expected_msg}'")

    print()
    return all_passed


def check_trigger_status_audit(
    mssql_conn: pyodbc.Connection,
    pg_conn: psycopg.Connection,
) -> bool:
    print("=== 4. DML Trigger Parity: trg_orders_status_audit ===")
    target_order_id = 1000

    try:
        with mssql_conn.cursor() as ms_cur:
            ms_cur.execute(
                "UPDATE [Sales].[Orders] SET Status = 'SHIPPED' WHERE OrderID = ?;",
                (target_order_id,),
            )
            ms_cur.execute(
                "UPDATE [Sales].[Orders] SET Status = 'SHIPPED' WHERE OrderID = ?;",
                (target_order_id,),
            )
            ms_cur.execute(
                "SELECT LogID, OrderID, OldStatus, NewStatus, ChangedAt "
                "FROM [Audit].[OrderStatusLog] ORDER BY LogID;"
            )
            ms_cols = [desc[0] for desc in ms_cur.description]
            ms_rows = [tuple(row) for row in ms_cur.fetchall()]
            ms_df = pd.DataFrame(ms_rows, columns=ms_cols)

        with pg_conn.cursor() as pg_cur:
            pg_cur.execute(
                "UPDATE sales.orders SET status = 'SHIPPED' WHERE order_id = %s;",
                (target_order_id,),
            )
            pg_cur.execute(
                "UPDATE sales.orders SET status = 'SHIPPED' WHERE order_id = %s;",
                (target_order_id,),
            )
            pg_cur.execute(
                "SELECT log_id, order_id, old_status, new_status, changed_at "
                "FROM audit.order_status_log ORDER BY log_id;"
            )
            pg_cols = [desc[0] for desc in pg_cur.description]
            pg_rows = pg_cur.fetchall()
            pg_df = pd.DataFrame(pg_rows, columns=pg_cols)

        ms_norm = normalize_df(ms_df, ignore_cols={"log_id", "changed_at"})
        pg_norm = normalize_df(pg_df, ignore_cols={"log_id", "changed_at"})

        if len(pg_norm) != 1:
            print(
                "FAIL: Expected exactly 1 audit row after status change + no-op update, "
                f"got {len(pg_norm)}\n"
            )
            return False

        pd.testing.assert_frame_equal(ms_norm, pg_norm, check_dtype=False)
        print("PASS: Audit log trigger parity verified (1 logged transition, no-op suppressed):")
        print(pg_norm.to_string(index=False))
        print()
        return True
    except AssertionError as exc:
        print(f"FAIL: Trigger audit mismatch detected:\n{exc}\n")
        return False
    finally:
        mssql_conn.rollback()
        pg_conn.rollback()


def check_case_insensitive_email_uniqueness(
    mssql_conn: pyodbc.Connection,
    pg_conn: psycopg.Connection,
) -> bool:
    print("=== 5. Collation Parity: Case-Insensitive Email Uniqueness (CITEXT) ===")
    uppercase_email = "MARIA@EXAMPLE.COM"
    ms_rejected = False
    pg_rejected = False

    # 1. Verify case-insensitive lookup parity
    with mssql_conn.cursor() as ms_cur, pg_conn.cursor() as pg_cur:
        ms_cur.execute(
            "SELECT CustomerID, FullName FROM [Sales].[Customers] WHERE Email = ?;",
            (uppercase_email,),
        )
        ms_lookup = ms_cur.fetchone()

        pg_cur.execute(
            "SELECT customer_id, full_name FROM sales.customers WHERE email = %s;",
            (uppercase_email,),
        )
        pg_lookup = pg_cur.fetchone()

    lookup_match = (
        (ms_lookup is not None)
        and (pg_lookup is not None)
        and (tuple(ms_lookup) == pg_lookup)
    )

    # 2. Verify duplicate-case insert raises unique constraint violation on both engines
    try:
        with mssql_conn.cursor() as ms_cur:
            ms_cur.execute(
                "INSERT INTO [Sales].[Customers] (FullName, Email) VALUES (?, ?);",
                ("Maria Duplicate", uppercase_email),
            )
    except pyodbc.IntegrityError:
        ms_rejected = True
    finally:
        mssql_conn.rollback()

    try:
        with pg_conn.cursor() as pg_cur:
            pg_cur.execute(
                "INSERT INTO sales.customers (full_name, email) VALUES (%s, %s);",
                ("Maria Duplicate", uppercase_email),
            )
    except psycopg.errors.UniqueViolation:
        pg_rejected = True
    finally:
        pg_conn.rollback()

    passed = lookup_match and ms_rejected and pg_rejected
    print(
        f"[{'PASS' if passed else 'FAIL'}] Case-insensitive lookup={lookup_match}, "
        f"MSSQL duplicate rejected={ms_rejected}, "
        f"PG CITEXT duplicate rejected={pg_rejected}\n"
    )
    return passed


def main() -> None:
    mssql_conn = get_mssql_conn()
    pg_conn = get_pg_conn()

    try:
        c1 = check_row_counts(mssql_conn, pg_conn)
        c2 = check_usp_place_order_valid(mssql_conn, pg_conn)
        c3 = check_usp_place_order_errors(mssql_conn, pg_conn)
        c4 = check_trigger_status_audit(mssql_conn, pg_conn)
        c5 = check_case_insensitive_email_uniqueness(mssql_conn, pg_conn)

        if c1 and c2 and c3 and c4 and c5:
            print("OVERALL PARITY GATE: PASSED")
        else:
            raise SystemExit("OVERALL PARITY GATE: FAILED")
    finally:
        mssql_conn.close()
        pg_conn.close()


if __name__ == "__main__":
    main()
