CREATE OR REPLACE FUNCTION sales.fn_trg_orders_status_audit()
RETURNS TRIGGER
LANGUAGE plpgsql
AS $$
BEGIN
    INSERT INTO audit.order_status_log (order_id, old_status, new_status)
    VALUES (NEW.order_id, OLD.status, NEW.status);
    RETURN NEW;
END;
$$;

DROP TRIGGER IF EXISTS trg_orders_status_audit ON sales.orders;

CREATE TRIGGER trg_orders_status_audit
AFTER UPDATE OF status ON sales.orders
FOR EACH ROW
WHEN (old.status IS DISTINCT FROM new.status)
EXECUTE FUNCTION sales.fn_trg_orders_status_audit();
