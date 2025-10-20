#!/bin/bash
# 创建最小可用版本 - 只包含核心文件

set -e

MINIMAL_DIR="../twitter-to-telegram-minimal"

echo "🎯 创建最小可用版本..."
echo "目标目录: $MINIMAL_DIR"
echo ""

# 删除旧的最小版本（如果存在）
if [ -d "$MINIMAL_DIR" ]; then
    echo "⚠️ 目标目录已存在，删除旧版本..."
    rm -rf "$MINIMAL_DIR"
fi

# 创建目录
mkdir -p "$MINIMAL_DIR"

echo "📦 复制核心文件..."

# 核心 Python 文件（运行必需）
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

echo ""
echo "核心代码:"
for file in "${CORE_FILES[@]}"; do
    if [ -f "$file" ]; then
        cp "$file" "$MINIMAL_DIR/"
        echo "  ✅ $file"
    else
        echo "  ⚠️ 未找到: $file"
    fi
done

# 配置文件
echo ""
echo "配置文件:"
cp "bot_config.json" "$MINIMAL_DIR/"
echo "  ✅ bot_config.json"
cp "requirements.txt" "$MINIMAL_DIR/"
echo "  ✅ requirements.txt"
cp ".gitignore" "$MINIMAL_DIR/" 2>/dev/null || true
echo "  ✅ .gitignore"

# 数据库文件（保持数据一致）
echo ""
echo "数据库文件:"
for db_file in subscriptions.db* tweet_cache.db*; do
    if [ -f "$db_file" ]; then
        cp "$db_file" "$MINIMAL_DIR/"
        echo "  ✅ $db_file"
    fi
done

# 文档文件（精简）
echo ""
echo "文档文件:"
cp "README.md" "$MINIMAL_DIR/"
echo "  ✅ README.md"
cp "USAGE.md" "$MINIMAL_DIR/"
echo "  ✅ USAGE.md"
cp "SIMPLE_DEPLOY.md" "$MINIMAL_DIR/"
echo "  ✅ SIMPLE_DEPLOY.md"
cp "DATA_FLOW.md" "$MINIMAL_DIR/"
echo "  ✅ DATA_FLOW.md"

# 部署脚本
echo ""
echo "部署脚本:"
cp "deploy_pack.sh" "$MINIMAL_DIR/"
echo "  ✅ deploy_pack.sh"

# 创建必要的目录
mkdir -p "$MINIMAL_DIR/temp_media"
mkdir -p "$MINIMAL_DIR/downloads"

# 创建简单的 README
cat > "$MINIMAL_DIR/README_MINIMAL.md" << 'EOF'
# Twitter to Telegram Bot - 最小版本

这是项目的最小可用版本，只包含核心功能文件。

## 📁 文件列表

### 核心代码 (10 个文件)
- `bot_main.py` - 主程序
- `bot_config.py` - 配置管理
- `telegram_bot.py` - Bot 核心
- `telegram_sender.py` - 消息发送
- `twitter_fetcher.py` - 推文获取
- `TwitterToTelegramConverter.py` - 推文转换
- `subscription_manager.py` - 订阅管理
- `media_worker.py` - 媒体处理
- `smart_media_downloader.py` - 智能下载
- `test_fetch_and_send.py` - 测试脚本

### 配置和数据
- `bot_config.json` - 运行配置
- `requirements.txt` - 依赖列表
- `subscriptions.db` - 订阅数据库
- `tweet_cache.db` - 推文缓存

### 文档
- `README.md` - 项目说明
- `USAGE.md` - 使用说明
- `SIMPLE_DEPLOY.md` - 部署指南

## 🚀 快速使用

### 本地测试
```bash
# 安装依赖
pip install -r requirements.txt

# 测试
python test_fetch_and_send.py --max-tweets 1
```

### 部署到服务器
按照 `SIMPLE_DEPLOY.md` 的指南操作。

## 📊 文件统计

- **Python 代码**: 10 个文件
- **配置文件**: 2 个
- **数据库**: 2 个 + WAL 文件
- **文档**: 3 个
- **总计**: ~20 个文件（vs 原项目 50+ 个文件）

✅ 精简、清爽、易于维护！
EOF

echo ""
echo "━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━"
echo "✅ 最小版本创建完成！"
echo "━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━"
echo ""
echo "📁 位置: $MINIMAL_DIR"
echo ""

# 统计文件
TOTAL_FILES=$(find "$MINIMAL_DIR" -type f | wc -l)
TOTAL_SIZE=$(du -sh "$MINIMAL_DIR" | cut -f1)

echo "📊 统计:"
echo "  • 文件数量: $TOTAL_FILES"
echo "  • 总大小: $TOTAL_SIZE"
echo ""
echo "📋 对比原项目:"
ORIG_FILES=$(find . -maxdepth 1 -type f | wc -l)
echo "  • 原项目文件: $ORIG_FILES (根目录)"
echo "  • 最小版本: $TOTAL_FILES (全部)"
echo ""
echo "🎯 下一步:"
echo "  1. 查看最小版本: cd $MINIMAL_DIR"
echo "  2. 测试运行: cd $MINIMAL_DIR && python test_fetch_and_send.py --max-tweets 1"
echo "  3. 部署: cd $MINIMAL_DIR && ./deploy_pack.sh"
echo ""
