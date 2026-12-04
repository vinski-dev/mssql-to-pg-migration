import os

import pyodbc
import psycopg
from dotenv import load_dotenv

load_dotenv()

MSSQL_SERVER = os.getenv("MSSQL_SERVER", "localhost")
MSSQL_DB = os.getenv("MSSQL_DB", "SalesOps_Legacy")
MSSQL_USER = os.getenv("MSSQL_USER", "sa")
MSSQL_PASSWORD = os.getenv("MSSQL_PASSWORD", "")

PG_HOST = os.getenv("PG_HOST", "localhost")
PG_PORT = int(os.getenv("PG_PORT", "5432"))
PG_DB = os.getenv("PG_DB", "salesops_pg")
PG_USER = os.getenv("PG_USER", "postgres")
PG_PASSWORD = os.getenv("PG_PASSWORD", "")

TABLES = [
    (
        "Sales",
        "Customers",
        "sales",
        "customers",
        [
            "CustomerID",
            "CustomerUUID",
            "FullName",
            "Email",
            "CreditLimit",
            "CreatedAt",
        ],
    ),
    (
        "Sales",
        "Orders",
        "sales",
        "orders",
        ["OrderID", "CustomerID", "OrderDate", "SubTotal", "Status"],
    ),
    (
        "Audit",
        "OrderStatusLog",
        "audit",
        "order_status_log",
        ["LogID", "OrderID", "OldStatus", "NewStatus", "ChangedAt"],
    ),
]

ms_conn = pyodbc.connect(
    "DRIVER={ODBC Driver 18 for SQL Server};"
    f"SERVER={MSSQL_SERVER};DATABASE={MSSQL_DB};UID={MSSQL_USER};PWD={MSSQL_PASSWORD};"
    "Encrypt=yes;TrustServerCertificate=yes;"
)
pg_conn = psycopg.connect(
    host=PG_HOST,
    port=PG_PORT,
    dbname=PG_DB,
    user=PG_USER,
    password=PG_PASSWORD,
)

try:
    with ms_conn.cursor() as ms_cur, pg_conn.cursor() as pg_cur:
        pg_cur.execute("SET session_replication_role = 'replica';")
        for ms_s, ms_t, pg_s, pg_t, cols in TABLES:
            col_list = ", ".join(f"[{c}]" for c in cols)
            ms_cur.execute(f"SELECT {col_list} FROM [{ms_s}].[{ms_t}];")
            rows = [tuple(r) for r in ms_cur.fetchall()]

            pg_cols = ", ".join(
                (
                    [
                        "customer_id",
                        "customer_uuid",
                        "full_name",
                        "email",
                        "credit_limit",
                        "created_at",
                    ]
                    if pg_t == "customers"
                    else [
                        "order_id",
                        "customer_id",
                        "order_date",
                        "sub_total",
                        "status",
                    ]
                    if pg_t == "orders"
                    else [
                        "log_id",
                        "order_id",
                        "old_status",
                        "new_status",
                        "changed_at",
                    ]
                )
            )
            placeholders = ", ".join(["%s"] * len(cols))
            pg_cur.execute(
                f'TRUNCATE TABLE "{pg_s}"."{pg_t}" RESTART IDENTITY CASCADE;'
            )
            if rows:
                pg_cur.executemany(
                    f'INSERT INTO "{pg_s}"."{pg_t}" ({pg_cols}) '
                    f"OVERRIDING SYSTEM VALUE VALUES ({placeholders});",
                    rows,
                )
            print(f"Loaded {len(rows)} rows into {pg_s}.{pg_t}")
        pg_cur.execute("SET session_replication_role = 'origin';")
    pg_conn.commit()
finally:
    ms_conn.close()
    pg_conn.close()
