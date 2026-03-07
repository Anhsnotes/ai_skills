# Top 5 Customers by Total Amount Spent

## Schema Overview

The dbt project at `test-dbt-project` has the following model layers:

**Staging models:**
- `stg_customers` — cleans raw customer records; columns: `customer_id`, `first_name`, `last_name`, `email`, `signup_date`
- `stg_orders` — cleans raw order records; columns: `order_id`, `customer_id`, `status`, `amount`, `order_date`

**Mart models:**
- `orders` — one row per order joined with customer details
- `customer_orders` — one row per customer with aggregated metrics, including `total_orders` and `total_spent`

## Approach

The `customer_orders` mart already aggregates `sum(amount) as total_spent` per customer, making it the ideal model to query. Sorting by `total_spent` descending and limiting to 5 rows gives the top 5 customers by total amount spent.

## SQL Query

```sql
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
```

## Notes

- `total_spent` in `customer_orders` is the sum of `amount` across all orders for each customer, sourced from the raw `orders` table.
- This query does not filter by order status, so all orders (placed, shipped, completed, return_pending, returned) are included in the total. If only completed/non-returned orders should count, a filter should be added upstream or in a subquery.
