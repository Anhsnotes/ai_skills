with source as (
    select * from {{ source('raw', 'orders') }}
),

renamed as (
    select
        id          as order_id,
        user_id     as customer_id,
        status,
        amount,
        created_at  as order_date
    from source
)

select * from renamed
