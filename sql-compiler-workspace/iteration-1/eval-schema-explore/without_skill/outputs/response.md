# dbt Project: jaffle_shop — Schema Exploration

## Project Overview

- **Project name:** jaffle_shop
- **Model paths:** `models/`
- **Staging schema:** `staging`
- **Marts schema:** `analytics`

---

## Raw Source Tables

These are the upstream raw tables defined under the `raw` source (database: `jaffle_shop`, schema: `raw`):

| Table | Description |
|---|---|
| `raw.orders` | Raw orders from the application database |
| `raw.customers` | Raw customer records from the application database |

---

## dbt Models

### Staging Layer (`models/staging/`)

| Model | Description |
|---|---|
| `stg_orders` | Cleaned and renamed orders from the raw source |
| `stg_customers` | Cleaned and renamed customer records |

**stg_orders** reads from `source('raw', 'orders')` and renames:
- `id` -> `order_id`
- `user_id` -> `customer_id`
- `created_at` -> `order_date`

**stg_customers** reads from `source('raw', 'customers')` and renames:
- `id` -> `customer_id`
- `created_at` -> `signup_date`

### Marts Layer (`models/marts/`)

| Model | Description |
|---|---|
| `orders` | One row per order, joined with customer details |
| `customer_orders` | One row per customer with aggregated order metrics |

---

## The `orders` Model — Dependencies

The `orders` mart model depends on **two staging models**:

1. **`stg_orders`** — provides order-level data (`order_id`, `customer_id`, `status`, `amount`, `order_date`)
2. **`stg_customers`** — provides customer details (`first_name`, `last_name`, `email`)

The model joins `stg_orders` and `stg_customers` on `customer_id` (left join) to produce a single enriched row per order.

### Full Dependency Chain for `orders`

```
raw.orders      -->  stg_orders  -->  orders
raw.customers   -->  stg_customers -->  orders
```

### Note on `customer_orders`

The `customer_orders` model depends on `orders` (not directly on the staging models), making its full lineage:

```
raw.orders      -->  stg_orders    -->  orders  -->  customer_orders
raw.customers   -->  stg_customers -->  orders  -->  customer_orders
```
