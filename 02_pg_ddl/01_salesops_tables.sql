CREATE EXTENSION IF NOT EXISTS citext;

CREATE SCHEMA IF NOT EXISTS sales;
CREATE SCHEMA IF NOT EXISTS audit;

-- Parent table: sales.customers (CITEXT preserves SQL Server CI collation semantics)
CREATE TABLE sales.customers (
    customer_id INTEGER GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    customer_uuid UUID NOT NULL DEFAULT GEN_RANDOM_UUID(),
    full_name VARCHAR(120) NOT NULL,
    email CITEXT NOT NULL,
    credit_limit NUMERIC(19, 4) NOT NULL DEFAULT 5000.00,
    created_at TIMESTAMPTZ (3) NOT NULL DEFAULT CURRENT_TIMESTAMP,
    CONSTRAINT uq_customers_email UNIQUE (email),
    CONSTRAINT chk_customers_email_len CHECK (LENGTH(email) <= 150)
);

-- Child table: sales.orders (includes generated stored column)
CREATE TABLE sales.orders (
    order_id INTEGER GENERATED ALWAYS AS IDENTITY (START WITH 1000 INCREMENT BY 1) PRIMARY KEY,
    customer_id INTEGER NOT NULL,
    order_date TIMESTAMPTZ (3) NOT NULL DEFAULT CURRENT_TIMESTAMP,
    sub_total NUMERIC(12, 2) NOT NULL,
    tax_amount NUMERIC(12, 2) GENERATED ALWAYS AS (ROUND(sub_total * 0.12, 2)) STORED,
    status VARCHAR(20) NOT NULL DEFAULT 'PENDING',
    CONSTRAINT fk_orders_customer_id
    FOREIGN KEY (customer_id) REFERENCES sales.customers (customer_id)
);

-- Supporting index on foreign key
CREATE INDEX idx_orders_customer_id ON sales.orders (customer_id);

-- Audit log table: audit.order_status_log
CREATE TABLE audit.order_status_log (
    log_id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    order_id INTEGER NOT NULL,
    old_status VARCHAR(20) NULL,
    new_status VARCHAR(20) NOT NULL,
    changed_at TIMESTAMPTZ (3) NOT NULL DEFAULT CURRENT_TIMESTAMP
);
