-- 恢复所有订阅
INSERT OR IGNORE INTO subscriptions (chat_id, username, added_at)
SELECT 
    '1844098478' as chat_id,
    username,
    strftime('%s', 'now') as added_at
FROM (
    SELECT username FROM tweet_state
    WHERE username NOT IN (SELECT username FROM subscriptions WHERE chat_id = '1844098478')
);

-- 显示恢复结果
SELECT COUNT(*) as total_subscriptions FROM subscriptions WHERE chat_id = '1844098478';