CREATE OR REPLACE FUNCTION sales.usp_place_order(
    p_customer_id INTEGER,
    p_sub_total NUMERIC(12, 2)
)
RETURNS TABLE (
    order_id INTEGER,
    customer_id INTEGER,
    sub_total NUMERIC(12, 2),
    tax_amount NUMERIC(12, 2),
    status VARCHAR(20),
    order_date TIMESTAMPTZ (3)
)
LANGUAGE plpgsql
AS $$
DECLARE
    v_limit NUMERIC(19, 4);
BEGIN
    SELECT c.credit_limit
      INTO v_limit
      FROM sales.customers AS c
     WHERE c.customer_id = p_customer_id;

    IF v_limit IS NULL THEN
        RAISE EXCEPTION 'Customer does not exist.'
            USING ERRCODE = 'P0001';
    END IF;

    IF p_sub_total > v_limit THEN
        RAISE EXCEPTION 'Order exceeds customer credit limit.'
            USING ERRCODE = 'P0002';
    END IF;

    RETURN QUERY
    INSERT INTO sales.orders (customer_id, sub_total, status)
    VALUES (p_customer_id, p_sub_total, 'CONFIRMED')
    RETURNING
        orders.order_id,
        orders.customer_id,
        orders.sub_total,
        orders.tax_amount,
        orders.status,
        orders.order_date;
END;
$$;
