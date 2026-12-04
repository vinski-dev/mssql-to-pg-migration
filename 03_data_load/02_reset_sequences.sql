SELECT SETVAL(
    PG_GET_SERIAL_SEQUENCE('sales.customers', 'customer_id'),
    COALESCE((SELECT MAX(customer_id) FROM sales.customers), 1),
    (SELECT EXISTS(SELECT 1 FROM sales.customers))
);

SELECT SETVAL(
    PG_GET_SERIAL_SEQUENCE('sales.orders', 'order_id'),
    COALESCE((SELECT MAX(order_id) FROM sales.orders), 1000),
    (SELECT EXISTS(SELECT 1 FROM sales.orders))
);

SELECT SETVAL(
    PG_GET_SERIAL_SEQUENCE('audit.order_status_log', 'log_id'),
    COALESCE((SELECT MAX(log_id) FROM audit.order_status_log), 1),
    (SELECT EXISTS(SELECT 1 FROM audit.order_status_log))
);
