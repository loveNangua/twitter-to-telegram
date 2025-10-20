-- 数据库性能优化 SQL
-- 为常用查询添加索引，提升查询速度

-- ============================================================
-- tweet_cache.db 优化
-- ============================================================

-- 1. 为 last_updated 添加索引（用于查询最近更新的用户）
CREATE INDEX IF NOT EXISTS idx_tweet_state_last_updated 
ON tweet_state(last_updated DESC);

-- 2. 为 username 添加索引（虽然已是主键，但确保优化）
-- username 已经是 PRIMARY KEY，不需要额外索引

-- 3. 组合索引：username + last_updated（用于特定用户的时间范围查询）
CREATE INDEX IF NOT EXISTS idx_tweet_state_user_updated 
ON tweet_state(username, last_updated);

-- ============================================================
-- subscriptions.db 优化
-- ============================================================

-- 4. 为 twitter_username 添加索引（用于查询订阅了某个用户的群聊）
CREATE INDEX IF NOT EXISTS idx_subscriptions_twitter_username 
ON subscriptions(twitter_username);

-- 5. 为 chat_id 添加索引（用于查询某个群聊的所有订阅）
CREATE INDEX IF NOT EXISTS idx_subscriptions_chat_id 
ON subscriptions(chat_id);

-- 6. 组合索引：chat_id + twitter_username（用于检查特定订阅是否存在）
CREATE INDEX IF NOT EXISTS idx_subscriptions_chat_twitter 
ON subscriptions(chat_id, twitter_username);

-- ============================================================
-- 查看索引创建结果
-- ============================================================

-- 查看 tweet_state 表的所有索引
.print "=== tweet_state 表索引 ==="
SELECT name, sql FROM sqlite_master 
WHERE type='index' AND tbl_name='tweet_state';

-- 查看 subscriptions 表的所有索引
.print ""
.print "=== subscriptions 表索引 ==="
SELECT name, sql FROM sqlite_master 
WHERE type='index' AND tbl_name='subscriptions';

-- ============================================================
-- 性能分析
-- ============================================================

.print ""
.print "=== 数据库性能分析 ==="

-- 分析表统计信息
ANALYZE;

-- 显示数据库大小
.print "数据库大小:"
SELECT page_count * page_size / 1024.0 / 1024.0 as size_mb 
FROM pragma_page_count(), pragma_page_size();

-- 显示记录数
.print ""
.print "记录统计:"
SELECT 'tweet_state' as table_name, COUNT(*) as count FROM tweet_state
UNION ALL
SELECT 'subscriptions' as table_name, COUNT(*) as count FROM subscriptions;
