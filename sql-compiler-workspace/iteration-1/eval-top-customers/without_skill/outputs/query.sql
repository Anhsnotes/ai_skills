SELECT
    customer_id,
    first_name,
    last_name,
    email,
    total_orders,
    total_spent
FROM customer_orders
ORDER BY total_spent DESC
LIMIT 5;
