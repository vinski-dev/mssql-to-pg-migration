insert into sales.customers (
   full_name,
   email,
   credit_limit
) values
   ( 'Maria Santos',
     'maria@example.com',
     15000.00 ),
   ( 'Carlos Reyes',
     'carlos@example.com',
     3000.00 );

-- 1. Verify order placement and generated tax_amount (300.00)
select *
  from sales.usp_place_order(
   1,
   2500.00
);

-- 2. Verify status audit trigger
update sales.orders
   set
   status = 'SHIPPED'
 where order_id = 1000;
select *
  from audit.order_status_log;

-- 3. Verify credit limit exception
select *
  from sales.usp_place_order(
   2,
   4000.00
);