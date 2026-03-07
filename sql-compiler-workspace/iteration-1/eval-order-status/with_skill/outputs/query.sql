SELECT
    status,
    COUNT(*) AS order_count
FROM analytics.orders
GROUP BY status
ORDER BY order_count DESC;
