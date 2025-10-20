#!/bin/bash
#
# 创建最小可行版本
# 只包含运行必需的核心文件
#

set -e

MINIMAL_DIR="../twitter-to-telegram-minimal"

echo "🚀 创建最小可行版本..."
echo ""

# 创建目录
rm -rf "$MINIMAL_DIR"
mkdir -p "$MINIMAL_DIR"

echo "📁 创建目录结构..."
mkdir -p "$MINIMAL_DIR/temp_media"

echo ""
echo "📦 复制核心 Python 文件..."

# 核心代码文件（运行必需）
CORE_FILES=(
    "bot_main.py"
    "bot_config.py"
    "twitter_fetcher.py"
    "telegram_bot.py"
    "telegram_sender.py"
    "subscription_manager.py"
    "TwitterToTelegramConverter.py"
    "media_worker.py"
    "smart_media_downloader.py"
)

for file in "${CORE_FILES[@]}"; do
    if [ -f "$file" ]; then
        cp "$file" "$MINIMAL_DIR/"
        echo "  ✅ $file"
    else
        echo "  ⚠️  $file (不存在)"
    fi
done

echo ""
echo "⚙️  复制配置文件..."

# 配置文件
CONFIG_FILES=(
    "bot_config.json"
    "bot_config.example.json"
    "requirements.txt"
)

for file in "${CONFIG_FILES[@]}"; do
    if [ -f "$file" ]; then
        cp "$file" "$MINIMAL_DIR/"
        echo "  ✅ $file"
    fi
done

echo ""
echo "🗄️  复制数据库文件..."

# 数据库（核心数据）
cp tweet_cache.db "$MINIMAL_DIR/"
echo "  ✅ tweet_cache.db"

cp subscriptions.db "$MINIMAL_DIR/"
echo "  ✅ subscriptions.db"

# WAL 文件（如果存在）
if [ -f "tweet_cache.db-wal" ]; then
    cp tweet_cache.db-wal "$MINIMAL_DIR/" 2>/dev/null || true
fi
if [ -f "tweet_cache.db-shm" ]; then
    cp tweet_cache.db-shm "$MINIMAL_DIR/" 2>/dev/null || true
fi

echo ""
echo "📝 创建精简文档..."

# 创建简化的 README
cat > "$MINIMAL_DIR/README.md" << 'EOF'
# Twitter to Telegram Bot - 最小版本

一个功能完整的 Telegram 机器人，自动转发 Twitter 推文。

## 快速开始

### 1. 安装依赖
```bash
pip install -r requirements.txt
```

### 2. 配置 Bot Token
编辑 `bot_config.json`，填入你的 Bot Token：
```json
{
  "bot_token": "YOUR_BOT_TOKEN",
  "admin_ids": [YOUR_TELEGRAM_ID]
}
```

### 3. 运行
```bash
python bot_main.py
```

## 主要命令

- `/start` - 开始使用
- `/help` - 帮助信息
- `/sub username` - 订阅 Twitter 用户
- `/unsub username` - 取消订阅
- `/list` - 查看订阅列表
- `/stats` - 查看统计信息

## 管理员命令

- `/admin_stats` - 全局统计
- `/admin_broadcast` - 发送广播

## 配置说明

关键配置项（在 `bot_config.json` 中）：

| 配置 | 说明 | 默认值 |
|------|------|--------|
| `check_interval` | 检查间隔（秒） | 600 |
| `max_concurrent_fetches` | 并发请求数 | 3 |
| `max_cache_users` | 最大缓存用户 | 500 |

## 文件结构

```
├── bot_main.py                      # 主入口
├── bot_config.py                    # 配置管理
├── twitter_fetcher.py               # Twitter 数据获取
├── telegram_bot.py                  # Telegram Bot 核心
├── telegram_sender.py               # 消息发送
├── subscription_manager.py          # 订阅管理
├── TwitterToTelegramConverter.py    # 推文转换
├── media_worker.py                  # 媒体处理
├── smart_media_downloader.py        # 智能下载
├── bot_config.json                  # 配置文件
├── requirements.txt                 # 依赖列表
├── tweet_cache.db                   # 推文缓存数据库
└── subscriptions.db                 # 订阅数据库
```

## 常见问题

### Bot 无法发送消息？
确保 Bot 已被添加到群组，且有发送消息权限。

### 如何获取 Telegram ID？
向 [@userinfobot](https://t.me/userinfobot) 发送消息。

### 推文获取失败？
检查网络连接和 API 配置。

## 性能优化

已应用的优化：
- ✅ 并发控制（3个请求）
- ✅ API 请求延迟（1秒）
- ✅ 内存优化（LRU缓存）
- ✅ 数据库索引
- ✅ 自动清理临时文件

## 部署

### 服务器部署（systemd）

1. 上传所有文件到服务器
2. 安装依赖：`pip install -r requirements.txt`
3. 创建 systemd 服务：

```ini
[Unit]
Description=Twitter to Telegram Bot
After=network.target

[Service]
Type=simple
User=root
WorkingDirectory=/path/to/bot
ExecStart=/usr/bin/python3 bot_main.py
Restart=always

[Install]
WantedBy=multi-user.target
```

4. 启动服务：
```bash
systemctl enable twitter-bot
systemctl start twitter-bot
```

## 许可证

MIT License
EOF

echo "  ✅ README.md"

# 创建 .gitignore
cat > "$MINIMAL_DIR/.gitignore" << 'EOF'
# Python
__pycache__/
*.py[cod]
*$py.class
*.so
.Python
venv/
env/

# 配置和数据
bot_config.json
*.db
*.db-wal
*.db-shm
*.log

# 临时文件
temp_media/
downloads/
*.tmp

# IDE
.vscode/
.idea/
*.swp
EOF

echo "  ✅ .gitignore"

echo ""
echo "📊 统计信息..."
echo ""

# 统计
TOTAL_FILES=$(find "$MINIMAL_DIR" -type f | wc -l | tr -d ' ')
PYTHON_FILES=$(find "$MINIMAL_DIR" -name "*.py" | wc -l | tr -d ' ')
TOTAL_SIZE=$(du -sh "$MINIMAL_DIR" | cut -f1)

echo "  文件总数: $TOTAL_FILES"
echo "  Python 文件: $PYTHON_FILES"
echo "  总大小: $TOTAL_SIZE"

echo ""
echo "✅ 最小可行版本创建完成！"
echo ""
echo "📍 位置: $MINIMAL_DIR"
echo ""
echo "🚀 使用方法:"
echo "  cd $MINIMAL_DIR"
echo "  pip install -r requirements.txt"
echo "  python bot_main.py"
echo ""
