# 使用说明 - Twitter to Telegram Bot (使用 CF Worker 代理)

## 快速开始

### 1. 激活虚拟环境

```bash
# 激活虚拟环境
source venv_new/bin/activate
```

### 2. 运行 Bot

#### 方式一：使用 aiogram（推荐，支持 CF Worker）
```bash
python start_aiogram_bot.py
```

#### 方式二：直接测试连接
```bash
python telegram_bot_aiogram.py
```

### 3. Bot 命令

在 Telegram 中使用以下命令：

**基础命令：**
- `/start` - 开始使用机器人
- `/help` - 显示帮助信息
- `/sub username1 username2` - 订阅Twitter用户（支持批量）
- `/unsub username` - 取消订阅
- `/list` - 查看当前订阅列表
- `/stats` - 查看统计信息
- `/fetch username` - 手动获取指定用户的推文

**管理员命令：**
- `/admin_stats` - 查看全局统计
- `/admin_broadcast 消息` - 向所有群聊广播
- `/setinterval 秒数` - 设置轮询间隔
- `/setbatch 数量` - 设置批处理大小

## 文件清理

如果需要清理项目中的无用文件：

```bash
# 1. 备份分析文档
mkdir -p backup/docs
mv memory_*.md long_term_memory_*.md incremental_*.md backup/docs/

# 2. 删除测试文件
rm -f test_*.py *_test.py

# 3. 删除数据库临时文件
rm -f *.db-shm *.db-wal

# 4. 删除旧的代理配置文件
rm -f configure_proxy.py fix_proxy_detection.py update_bot_proxy.py telegram_api_simple.py

# 5. 备份并删除旧版Bot（可选）
mkdir -p backup/old_bot
mv telegram_bot.py telegram_sender.py backup/old_bot/
```

## 配置说明

确保 `bot_config.json` 中包含以下配置：

```json
{
    "bot_token": "YOUR_BOT_TOKEN",
    "admin_ids": [YOUR_ADMIN_ID],
    "subscriptions_file": "subscriptions.json",
    "max_video_size_mb": 50,
    "check_interval": 1800,
    "immediate_fetch_on_subscribe": true
}
```

## CF Worker 代理

Bot 已配置使用您的 Cloudflare Worker 代理：
- 代理地址：`https://tgbot.adorerx0107.workers.dev`
- 无需额外配置，自动使用代理访问 Telegram API

## 故障排除

### 1. Bot 无法连接
- 检查 CF Worker 是否正常工作
- 确认 Bot Token 正确
- 检查网络连接

### 2. 命令无响应
- 确认已将 Bot 添加到群聊
- 检查 Bot 是否有发送消息权限
- 查看日志文件 `bot_aiogram.log`

### 3. 订阅无效
- 确认Twitter用户名正确（不需要@符号）
- 检查 `subscriptions.json` 文件

## 日志查看

```bash
# 实时查看日志
tail -f bot_aiogram.log

# 查看错误日志
grep ERROR bot_aiogram.log
```

## Git 操作

```bash
# 保存当前进度
git add -A
git commit -m "您的提交信息"

# 查看状态
git status

# 查看提交历史
git log --oneline
```