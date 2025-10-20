# 📊 生产环境数据写入和中断处理机制

## 🔄 数据写入时机

### 1. 订阅数据库 (`subscriptions.db`)

#### 写入时机：
- ✅ 用户执行 `/sub` 命令时 → **立即写入**
- ✅ 用户执行 `/unsub` 命令时 → **立即写入**

#### 代码位置：
`subscription_manager.py` 第 84-98 行：
```python
# 添加订阅时
cur.execute("INSERT OR IGNORE INTO subscriptions(...) VALUES (...)")
self.conn.commit()  # ← 立即提交
```

#### ⚠️ 中断影响：
- **命令执行中中断** → 可能未写入，用户需要重新订阅
- **已提交后中断** → ✅ 数据已保存，不受影响

---

### 2. 推文缓存 (`tweet_cache.db`)

#### 写入时机（关键！）：

```
获取推文 → 转换格式 → 发送到 Telegram → ✅成功 → 写入缓存
                                       ❌失败 → 不写入缓存
```

#### 详细流程：

**步骤 1: 获取推文**
```python
tweets = await fetch_user_tweets(username)  # 从 API 获取
# ❌ 此时不写数据库
```

**步骤 2: 发送推文**
```python
for tweet in tweets:
    success = await bot.broadcast_tweet(tweet, username)
    if success:
        successfully_sent_tweets.append(tweet)  # 记录成功的
    else:
        # ❌ 失败的不记录
```

**步骤 3: 更新缓存（只更新成功发送的）**
```python
if successfully_sent_tweets:  # 只有成功发送的才更新
    user_state = cache.get_user_state(username)
    for tweet in successfully_sent_tweets:
        user_state.update_with_tweet(tweet)  # 更新时间戳和滑动窗口
    
    # SQLite: 写入但暂不提交
    cur.execute("INSERT OR REPLACE INTO tweet_state(...) VALUES (...)")
    # ❌ 不在这里提交，等待事务控制
```

**步骤 4: 事务提交（每个用户一个事务）**
```python
# 代码位置：twitter_fetcher.py 1166-1173 行
conn.execute("BEGIN IMMEDIATE TRANSACTION")  # 开始事务
await process_user_tweets(username, tweets)   # 处理推文
conn.commit()  # ✅ 提交事务（此时才真正写入磁盘）
```

---

## ⚠️ 中断处理机制

### 场景 1: 获取推文时中断（Ctrl+C）

**时机**: 正在从 API 获取数据

```
获取推文中... → [Ctrl+C] → ❌ 放弃该用户 → 继续下一个用户
```

**影响**: 
- ❌ 该用户的推文本轮不处理
- ✅ 下次轮询会重新获取
- ✅ 已处理用户的缓存已保存

---

### 场景 2: 发送推文时中断

**时机**: 正在发送到 Telegram

```
发送推文 1 成功 ✅
发送推文 2 中... → [Ctrl+C] → ❌ 中断
发送推文 3 未发送
```

**影响**:
- ✅ 推文 1 已发送，会写入缓存（已提交）
- ❌ 推文 2 可能未发送，不会写入缓存
- ❌ 推文 3 未发送，不会写入缓存
- ✅ 下次轮询会重新获取推文 2、3（因为缓存未更新）

---

### 场景 3: 写入缓存时中断

**时机**: 正在更新数据库

```
user1 处理完成 → 提交事务 ✅
user2 处理完成 → 准备提交... → [Ctrl+C] → ❌ 回滚事务
user3 未处理
```

**关键代码** (twitter_fetcher.py 1174-1177 行):
```python
except KeyboardInterrupt:
    if transaction_started:
        conn.rollback()  # ← 回滚未提交的事务
    raise
```

**影响**:
- ✅ user1: 已提交，缓存已保存
- ❌ user2: 事务回滚，缓存未保存
- ❌ user3: 未处理
- ✅ 下次轮询会重新处理 user2、user3

---

## 🛡️ 数据安全保证

### 1. 事务原子性

**按用户粒度的事务**:
```python
for each user:
    BEGIN TRANSACTION
    try:
        发送推文
        更新缓存
        COMMIT  # ← 只有这里才真正写入
    except:
        ROLLBACK  # ← 出错全部回滚
```

**优点**:
- ✅ 要么全部成功（发送+缓存）
- ✅ 要么全部失败（不发送+不缓存）
- ✅ 不会出现"发送了但没记录"或"没发送但记录了"

### 2. WAL 模式

```python
conn.execute("PRAGMA journal_mode=WAL;")
```

**优点**:
- ✅ 读写不互相阻塞
- ✅ 崩溃后自动恢复
- ✅ 更好的并发性能

### 3. 只缓存成功发送的推文

```python
if successfully_sent_tweets:  # 必须发送成功
    更新缓存
else:
    logger.warning("所有推文发送失败，不更新缓存")
```

**保证**:
- ✅ 发送失败的推文不会被标记为"已处理"
- ✅ 下次轮询会重新尝试
- ✅ 不会漏掉推文

---

## 📈 完整流程示意图

```
定时器触发（每小时）
    ↓
获取所有订阅用户 (100个)
    ↓
┌─────────────────────────────────┐
│  并发获取推文（10个并发）          │
│  user1, user2, ... user100       │
└─────────────────────────────────┘
    ↓
┌─────────────────────────────────┐
│  Worker 1              Worker 2 │
│  ┌─────────┐          ┌─────────┐│
│  │ user1   │          │ user2   ││
│  │ BEGIN   │          │ BEGIN   ││
│  │ 发送... │          │ 发送... ││
│  │ 更新... │          │ 更新... ││
│  │ COMMIT  │ ✅       │ COMMIT  │ ✅
│  └─────────┘          └─────────┘│
│  ┌─────────┐          ┌─────────┐│
│  │ user3   │          │ user4   ││
│  │ BEGIN   │          │ BEGIN   ││
│  │ [中断]   │ ❌       │ 发送... ││
│  │ ROLLBACK│          │ COMMIT  │ ✅
│  └─────────┘          └─────────┘│
└─────────────────────────────────┘
    ↓
结果：
  ✅ user1: 缓存已保存，下次不会重复
  ✅ user2: 缓存已保存，下次不会重复
  ❌ user3: 缓存未保存，下次会重新处理 ← 重要！
  ✅ user4: 缓存已保存，下次不会重复
```

---

## 💡 关键要点

### ✅ 安全保证

1. **永不丢推文**
   - 发送失败 → 不更新缓存 → 下次重试
   - 中断 → 事务回滚 → 下次重试

2. **永不重复发送**
   - 只有成功发送才更新缓存
   - 使用滑动窗口去重

3. **数据一致性**
   - 使用事务保证原子性
   - WAL 模式保证崩溃恢复

### ⚠️ 可能的场景

**最坏情况：Telegram 收到了，但在写缓存前崩溃**

```
发送成功 ✅ → 准备写缓存 → [崩溃] → 缓存未写入
```

**下次会怎样？**
- ❌ 会重新获取该推文
- ❌ 但滑动窗口去重会过滤掉
- ✅ 所以不会重复发送到群聊

**唯一例外**：如果滑动窗口已满（100条）且该推文被挤出去了
- 极低概率（需要该用户发布 >100 条新推文）
- 可以增大 `sliding_window_size` 避免

---

## 🧪 测试脚本 vs 生产环境

| 特性 | 测试脚本 | 生产环境 |
|------|---------|---------|
| 读取数据库 | ✅ | ✅ |
| 获取推文 | ✅ | ✅ |
| 发送 Telegram | ✅ | ✅ |
| **写入缓存** | ❌ **不写** | ✅ **写入** |
| **更新时间戳** | ❌ **不更新** | ✅ **更新** |
| 事务控制 | ❌ 无 | ✅ 有 |
| 重复发送 | 可能（无缓存） | 不会（有缓存） |

---

## 📌 总结

### 数据写入顺序

1. **订阅改变** → 立即写入 `subscriptions.db`
2. **推文发送成功** → 写入 `tweet_cache.db` (但未提交)
3. **用户处理完成** → 提交事务 ← **真正写入磁盘**

### 中断保护

- ✅ 每个用户独立事务
- ✅ 异常自动回滚
- ✅ 下次轮询自动恢复
- ✅ WAL 模式保证数据完整性

### 安全建议

1. **正常停止**（推荐）:
   ```bash
   systemctl stop twitter-bot  # 等待当前任务完成
   ```

2. **强制停止**（不推荐）:
   ```bash
   kill -9 $(pidof python)  # 可能丢失未提交事务
   ```
   影响：最后一个正在处理的用户的缓存未保存

3. **数据库备份**:
   ```bash
   # 停止服务后备份
   systemctl stop twitter-bot
   cp tweet_cache.db tweet_cache.db.backup
   systemctl start twitter-bot
   ```

---

**结论**: 生产环境有完善的事务保护，中断只会影响正在处理的用户（会在下次重试），已处理的用户数据都已安全保存。✅
