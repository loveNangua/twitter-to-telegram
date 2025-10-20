-- 更新所有用户的last_updated时间为2025-10-11 00:30:00

BEGIN TRANSACTION;

-- 更新所有现有记录的last_updated时间
UPDATE tweet_state
SET last_updated = '2025-10-11T00:30:00'
WHERE 1=1;

-- 为所有订阅的用户创建cache记录（如果不存在）
-- 使用10月11日0:30的时间
INSERT OR IGNORE INTO tweet_state (username, last_timestamp, sliding_window, sliding_window_size, last_updated)
SELECT
    LOWER(username) as username,
    0 as last_timestamp,
    '[]' as sliding_window,
    100 as sliding_window_size,
    '2025-10-11T00:30:00' as last_updated
FROM subscriptions
WHERE chat_id = '1844098478';

-- 再次更新确保所有记录都是目标时间
UPDATE tweet_state
SET last_updated = '2025-10-11T00:30:00'
WHERE username IN (SELECT LOWER(username) FROM subscriptions WHERE chat_id = '1844098478');

COMMIT;

-- 显示更新结果
SELECT COUNT(*) as total_cached_users,
       MIN(last_updated) as earliest_update,
       MAX(last_updated) as latest_update
FROM tweet_state;

-- 显示前10个用户的状态
SELECT username, last_timestamp, last_updated
FROM tweet_state
LIMIT 10;
