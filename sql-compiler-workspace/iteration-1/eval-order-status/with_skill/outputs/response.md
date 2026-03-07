# Orders by Status

## SQL Query

```sql
SELECT
    status,
    COUNT(*) AS order_count
FROM analytics.orders
GROUP BY status
ORDER BY order_count DESC;
```

## Results

Could not execute query — no Postgres database connection is available.

**Error:** Connection error when running `run_query.py` (expected in this environment — no real Postgres instance is configured).

The query targets `analytics.orders`, which is the fully-qualified table name for the `orders` mart model in the `jaffle_shop` dbt project (defined in `models/marts/orders.sql`, materialized under the `analytics` schema per `dbt_project.yml`).

The `status` column contains values: `placed`, `shipped`, `completed`, `return_pending`, `returned` (as documented in `models/marts/schema.yml`).

When run against a populated database, the results would look like:

| status | order_count |
|----------------|-------------|
| completed | ... |
| placed | ... |
| shipped | ... |
| return_pending | ... |
| returned | ... |
