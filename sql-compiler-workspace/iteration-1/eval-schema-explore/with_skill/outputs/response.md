# dbt Project: Available Tables, Models, and Lineage

## Project Overview

**Project name:** jaffle_shop
**Profile:** jaffle_shop

---

## Sources (Raw Tables)

These are the raw tables that dbt reads from. They live in the `jaffle_shop` database, `raw` schema.

| Source Key | Full Table Name | Description | Columns |
|---|---|---|---|
| `raw.orders` | `jaffle_shop.raw.orders` | Raw orders from the application database | id, user_id, status, amount, created_at |
| `raw.customers` | `jaffle_shop.raw.customers` | Raw customer records from the application database | id, user_id, first_name, last_name, email, created_at |

---

## Models

### Staging Layer (schema: `staging`)

| Model | Full Table Name | Description | Columns |
|---|---|---|---|
| `stg_orders` | `jaffle_shop.staging.stg_orders` | Cleaned and renamed orders from the raw source | order_id, customer_id, status, amount, order_date |
| `stg_customers` | `jaffle_shop.staging.stg_customers` | Cleaned and renamed customer records | customer_id, first_name, last_name, email, signup_date |

### Marts Layer (schema: `analytics`)

| Model | Full Table Name | Description | Columns |
|---|---|---|---|
| `orders` | `jaffle_shop.analytics.orders` | One row per order, joined with customer details | order_id, customer_id, first_name, last_name, email, status, amount, order_date |
| `customer_orders` | `jaffle_shop.analytics.customer_orders` | One row per customer with aggregated order metrics | customer_id, first_name, last_name, email, total_orders, total_spent, first_order_date, most_recent_order_date |

---

## The `orders` Model: Dependencies

The `orders` model (`jaffle_shop.analytics.orders`) depends on two staging models:

```
orders (jaffle_shop.analytics.orders)
├── ref('stg_orders')  →  jaffle_shop.staging.stg_orders
│     └── source('raw', 'orders')  →  jaffle_shop.raw.orders
└── ref('stg_customers')  →  jaffle_shop.staging.stg_customers
      └── source('raw', 'customers')  →  jaffle_shop.raw.customers
```

**Direct dependencies (via `ref()`):**
- `stg_orders` — provides order_id, customer_id, status, amount, order_date
- `stg_customers` — provides customer_id, first_name, last_name, email

**Transitive dependencies (via `source()` inside the staging models):**
- `jaffle_shop.raw.orders` (read by `stg_orders`)
- `jaffle_shop.raw.customers` (read by `stg_customers`)

**What the model does:** It joins `stg_orders` and `stg_customers` on `customer_id` (left join) to produce one row per order enriched with customer name and email details.

---

## Full Lineage Summary

```
jaffle_shop.raw.orders
    └──> stg_orders (staging.stg_orders)
              └──> orders (analytics.orders)
                        └──> customer_orders (analytics.customer_orders)

jaffle_shop.raw.customers
    └──> stg_customers (staging.stg_customers)
              └──> orders (analytics.orders)
                        └──> customer_orders (analytics.customer_orders)
```
