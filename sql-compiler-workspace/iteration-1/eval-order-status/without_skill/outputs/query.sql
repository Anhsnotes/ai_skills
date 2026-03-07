SELECT
    status,
    COUNT(*) AS order_count
FROM jaffle_shop_analytics.orders
GROUP BY status
ORDER BY order_count DESC;
