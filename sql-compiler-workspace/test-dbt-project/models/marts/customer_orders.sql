with orders as (
    select * from {{ ref('orders') }}
),

final as (
    select
        customer_id,
        first_name,
        last_name,
        email,
        count(order_id)         as total_orders,
        sum(amount)             as total_spent,
        min(order_date)         as first_order_date,
        max(order_date)         as most_recent_order_date
    from orders
    group by 1, 2, 3, 4
)

select * from final
