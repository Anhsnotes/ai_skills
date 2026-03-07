# Top 5 Customers by Total Amount Spent

## SQL Query

```sql
SELECT
    customer_id,
    first_name,
    last_name,
    email,
    total_orders,
    total_spent
FROM analytics.customer_orders
ORDER BY total_spent DESC
LIMIT 5;
```

## How the query was generated

The dbt project (`jaffle_shop`) contains a marts model `customer_orders` (mapped to `analytics.customer_orders`) that already aggregates order data per customer. It includes a `total_spent` column (total dollar amount spent by each customer). The query simply selects from this model, orders by `total_spent` descending, and limits to 5 rows.

**Model lineage:**
- `analytics.customer_orders` refs `analytics.orders`
- `analytics.orders` refs `jaffle_shop_staging.stg_orders` and `jaffle_shop_staging.stg_customers`
- Staging models source from `jaffle_shop.raw.orders` and `jaffle_shop.raw.customers`

## Results

> **Connection error:** The query could not be executed because no Postgres database is available. The `run_query.py` script failed with a connection error (no real database configured). The SQL above is correct and ready to run against a live database.

| customer_id | first_name | last_name | email | total_orders | total_spent |
|-------------|------------|-----------|-------|--------------|-------------|
| (no data — connection error) | | | | | |
