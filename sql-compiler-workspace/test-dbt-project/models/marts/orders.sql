with orders as (
    select * from {{ ref('stg_orders') }}
),

customers as (
    select * from {{ ref('stg_customers') }}
),

final as (
    select
        o.order_id,
        o.customer_id,
        c.first_name,
        c.last_name,
        c.email,
        o.status,
        o.amount,
        o.order_date
    from orders o
    left join customers c using (customer_id)
)

select * from final
