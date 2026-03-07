# Order Status Breakdown

## Schema Analysis

The dbt project (`jaffle_shop`) defines the following relevant models:

- **Source table**: `jaffle_shop.raw.orders` — raw orders with columns: `id`, `user_id`, `status`, `amount`, `created_at`
- **Staging model**: `stg_orders` (materialized in the `staging` schema) — renames columns to `order_id`, `customer_id`, `status`, `amount`, `order_date`
- **Mart model**: `orders` (materialized in the `analytics` schema) — joins orders with customer details; exposes `order_id`, `customer_id`, `first_name`, `last_name`, `email`, `status`, `amount`, `order_date`

The `status` column can hold the values: `placed`, `shipped`, `completed`, `return_pending`, `returned`.

## SQL Query

To get the count of orders per status, query the `orders` mart model:

```sql
SELECT
    status,
    COUNT(*) AS order_count
FROM jaffle_shop_analytics.orders
GROUP BY status
ORDER BY order_count DESC;
```

## Notes

- The `orders` mart model is the best table to query for this question since it is the final, cleaned representation of orders.
- The `+schema: analytics` setting in `dbt_project.yml` means dbt materializes mart models into a schema named `analytics` (typically `jaffle_shop_analytics` when combined with the project name, depending on the profile configuration). Adjust the schema/database prefix to match your target environment if needed.
- Possible status values per the schema documentation: `placed`, `shipped`, `completed`, `return_pending`, `returned`.
