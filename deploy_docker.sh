#!/bin/bash
# Docker 部署脚本

set -e

echo "🐳 Docker 部署脚本"
echo "=================================================="
echo ""

# 创建部署目录
DEPLOY_DIR="twitter-bot-docker-deploy"
rm -rf "$DEPLOY_DIR"
mkdir -p "$DEPLOY_DIR"

echo "📦 准备部署文件..."

# 核心 Python 文件
CORE_FILES=(
    "bot_main.py"
    "bot_config.py"
    "telegram_bot.py"
    "telegram_sender.py"
    "twitter_fetcher.py"
    "TwitterToTelegramConverter.py"
    "subscription_manager.py"
    "media_worker.py"
    "smart_media_downloader.py"
    "test_fetch_and_send.py"
)

for file in "${CORE_FILES[@]}"; do
    if [ -f "$file" ]; then
        cp "$file" "$DEPLOY_DIR/"
        echo "  ✓ $file"
    fi
done

# Docker 相关文件
cp Dockerfile "$DEPLOY_DIR/"
cp docker-compose.yml "$DEPLOY_DIR/"
cp docker-compose.test.yml "$DEPLOY_DIR/"
cp .dockerignore "$DEPLOY_DIR/"
echo "  ✓ Docker 配置文件"

# 配置和文档
cp requirements.txt "$DEPLOY_DIR/"
cp README.md "$DEPLOY_DIR/"
echo "  ✓ 配置文件"

# 数据库文件
for db_file in subscriptions.db* tweet_cache.db*; do
    if [ -f "$db_file" ]; then
        cp "$db_file" "$DEPLOY_DIR/"
        echo "  ✓ $db_file"
    fi
done

# 配置文件（检查是否存在）
if [ -f "bot_config.json" ]; then
    cp "bot_config.json" "$DEPLOY_DIR/"
    echo "  ✓ bot_config.json"
else
    echo "  ⚠️ bot_config.json 不存在，需要在服务器上配置"
fi

# 创建必要的目录
mkdir -p "$DEPLOY_DIR/temp_media"
mkdir -p "$DEPLOY_DIR/downloads"
mkdir -p "$DEPLOY_DIR/logs"

# 创建服务器端测试脚本
cat > "$DEPLOY_DIR/test_on_server.sh" << 'EOF'
#!/bin/bash
# 服务器端测试脚本 - 只测试，不启动服务

echo "🧪 Docker 测试模式"
echo "=================================================="
echo ""

# 检查 Docker 是否安装
if ! command -v docker &> /dev/null; then
    echo "❌ Docker 未安装！"
    echo "安装命令:"
    echo "  curl -fsSL https://get.docker.com | sh"
    exit 1
fi

# 检查 Docker Compose
HAS_COMPOSE_V2=false
HAS_COMPOSE_V1=false

if docker compose version &> /dev/null; then
    HAS_COMPOSE_V2=true
    COMPOSE_CMD="docker compose"
elif command -v docker-compose &> /dev/null; then
    HAS_COMPOSE_V1=true
    COMPOSE_CMD="docker-compose"
else
    echo "❌ Docker Compose 未安装！"
    echo "安装命令:"
    echo "  apt install -y docker-compose"
    exit 1
fi

echo "✅ Docker 环境检查通过"
echo ""

# 构建镜像
echo "📦 构建 Docker 镜像（首次会较慢）..."
$COMPOSE_CMD -f docker-compose.test.yml build

echo ""
echo "🧪 运行测试（从数据库读取订阅，发送到管理员）..."
echo "━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━"
echo ""

# 运行测试容器（--max-tweets 1 表示每个用户只发1条）
$COMPOSE_CMD -f docker-compose.test.yml run --rm twitter-bot-test

echo ""
echo "━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━"
echo "✅ 测试完成！"
echo ""
echo "请检查 Telegram 管理员私聊是否收到推文"
echo ""
echo "📊 如果测试成功，可以："
echo "  1️⃣ 调整测试数量: ./test_more.sh"
echo "  2️⃣ 启动生产服务: ./start_production.sh"
echo ""
EOF

chmod +x "$DEPLOY_DIR/test_on_server.sh"

# 创建测试更多推文的脚本
cat > "$DEPLOY_DIR/test_more.sh" << 'EOF'
#!/bin/bash
# 测试更多推文（每个用户 3 条）

COMPOSE_CMD="docker-compose"
if docker compose version &> /dev/null; then
    COMPOSE_CMD="docker compose"
fi

echo "🧪 测试模式 - 每个用户发送 3 条推文"
echo ""

$COMPOSE_CMD -f docker-compose.test.yml run --rm twitter-bot-test python test_fetch_and_send.py --max-tweets 3 --config /app/data/bot_config.json

echo ""
echo "✅ 测试完成！"
EOF

chmod +x "$DEPLOY_DIR/test_more.sh"

# 创建生产启动脚本
cat > "$DEPLOY_DIR/start_production.sh" << 'EOF'
#!/bin/bash
# 启动生产服务

echo "🚀 启动生产服务..."

# 启动容器（后台运行）
docker-compose up -d

echo ""
echo "✅ 服务已启动！"
echo ""
echo "📊 查看状态:"
echo "  docker-compose ps"
echo ""
echo "📋 查看日志:"
echo "  docker-compose logs -f"
echo ""
echo "🛑 停止服务:"
echo "  docker-compose down"
echo ""
EOF

chmod +x "$DEPLOY_DIR/start_production.sh"

# 创建停止脚本
cat > "$DEPLOY_DIR/stop_service.sh" << 'EOF'
#!/bin/bash
# 停止服务

echo "🛑 停止服务..."
docker-compose down

echo "✅ 服务已停止"
EOF

chmod +x "$DEPLOY_DIR/stop_service.sh"

# 创建服务器端 README
cat > "$DEPLOY_DIR/SERVER_README.md" << 'EOF'
# 服务器部署说明

## 📋 部署步骤

1. **测试运行** (推荐先做)
   ```bash
   ./test_on_server.sh
   ```
   检查你的 Telegram 管理员私聊，应该收到测试推文

2. **启动生产服务** (测试通过后)
   ```bash
   ./start_production.sh
   ```

3. **查看日志**
   ```bash
   docker-compose logs -f
   # 或
   tail -f logs/bot.log
   ```

4. **停止服务**
   ```bash
   ./stop_service.sh
   # 或
   docker-compose down
   ```

## 🔧 常用命令

```bash
# 查看容器状态
docker-compose ps

# 查看实时日志
docker-compose logs -f twitter-bot

# 重启容器
docker-compose restart

# 进入容器
docker-compose exec twitter-bot bash

# 更新代码后重新构建
docker-compose build --no-cache
docker-compose up -d

# 备份数据库
cp subscriptions.db subscriptions.db.backup.$(date +%Y%m%d)
cp tweet_cache.db tweet_cache.db.backup.$(date +%Y%m%d)
```

## 📊 数据持久化

数据库和配置文件通过 volume 挂载，存储在：
- `./subscriptions.db`
- `./tweet_cache.db`
- `./bot_config.json`
- `./logs/`

容器删除重建不会丢失数据。

## ⚠️ 注意事项

1. 确保 `bot_config.json` 存在且配置正确
2. 数据库文件会实时更新
3. 日志文件在 `logs/` 目录下
4. 容器会自动重启（restart: always）
EOF

# 打包
echo ""
echo "🗜️ 压缩打包..."
ARCHIVE_NAME="twitter-bot-docker-$(date +%Y%m%d_%H%M%S).tar.gz"
tar -czf "$ARCHIVE_NAME" "$DEPLOY_DIR"

# 清理临时目录
rm -rf "$DEPLOY_DIR"

# 显示结果
ARCHIVE_SIZE=$(du -h "$ARCHIVE_NAME" | cut -f1)
echo ""
echo "✅ Docker 部署包已创建！"
echo ""
echo "📦 文件名: $ARCHIVE_NAME"
echo "📊 大小: $ARCHIVE_SIZE"
echo ""
echo "━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━"
echo "📤 部署步骤:"
echo "━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━"
echo ""
echo "1️⃣ 上传到服务器:"
echo "   scp $ARCHIVE_NAME root@188.239.16.232:/root/"
echo ""
echo "2️⃣ 在服务器上解压:"
echo "   ssh root@188.239.16.232"
echo "   cd /root"
echo "   tar -xzf $ARCHIVE_NAME"
echo "   cd twitter-bot-docker-deploy"
echo ""
echo "3️⃣ 测试运行（发送到管理员）:"
echo "   ./test_on_server.sh"
echo ""
echo "4️⃣ 启动生产服务（测试通过后）:"
echo "   ./start_production.sh"
echo ""
echo "5️⃣ 查看日志:"
echo "   docker-compose logs -f"
echo ""
