#!/bin/bash
# 清理项目中的临时文件和不需要的文件

echo "🧹 开始清理项目..."

# 不需要的文件列表
FILES_TO_DELETE=(
    "CFScraper.py"                    # 已不使用浏览器爬虫
    "bot.log.old"                     # 旧日志
    "bot.log"                         # 当前日志（部署时会重新生成）
    "bot_run.log"                     # 日志
    "bot_new.log"                     # 日志
    "testfile"                        # 测试文件
    "all_users.txt"                   # 临时文件
    "cache.db"                        # 空文件
    "subscriptions.json"              # 旧格式，已改用 SQLite
    "tweet_cache.backup.db"           # 备份文件
    "replay_cache_transaction.py"    # 临时脚本
    "send_test_message.py"            # 旧测试脚本
    "start_bot.sh"                    # 旧启动脚本
    ".DS_Store"                       # macOS 系统文件
)

# SQL 脚本（临时维护脚本）
SQL_FILES=(
    "reset_cache_to_baseline.sql"
    "reset_cache.sql"
    "update_cache_timestamp_v2.sql"
    "update_cache_timestamp.sql"
    "batch_insert_subscriptions.sql"
    "restore_subscriptions.sql"
)

# 删除文件
for file in "${FILES_TO_DELETE[@]}"; do
    if [ -f "$file" ]; then
        echo "  ❌ 删除: $file"
        rm "$file"
    fi
done

# 删除 SQL 脚本
for file in "${SQL_FILES[@]}"; do
    if [ -f "$file" ]; then
        echo "  ❌ 删除: $file"
        rm "$file"
    fi
done

# 清理临时目录但保留目录本身
if [ -d "temp_media" ]; then
    echo "  🗑️ 清理 temp_media/ 目录"
    rm -rf temp_media/*
fi

if [ -d "downloads" ]; then
    echo "  🗑️ 清理 downloads/ 目录"
    rm -rf downloads/*
fi

# 清理 Python 缓存
echo "  🗑️ 清理 Python 缓存"
find . -type d -name "__pycache__" -exec rm -rf {} + 2>/dev/null || true
find . -type f -name "*.pyc" -delete 2>/dev/null || true
find . -type f -name "*.pyo" -delete 2>/dev/null || true

# 清理 IDE 配置（可选）
if [ -d ".vscode" ]; then
    echo "  🗑️ 清理 .vscode/ 目录"
    rm -rf .vscode
fi

if [ -d ".idea" ]; then
    echo "  🗑️ 清理 .idea/ 目录"
    rm -rf .idea
fi

if [ -d ".claude" ]; then
    echo "  🗑️ 清理 .claude/ 目录"
    rm -rf .claude
fi

echo ""
echo "✅ 清理完成！"
echo ""
echo "📦 保留的核心文件："
echo "  • Python 源码文件"
echo "  • 数据库文件 (subscriptions.db, tweet_cache.db)"
echo "  • 配置文件 (bot_config.json, bot_config.example.json)"
echo "  • 文档文件 (README.md, USAGE.md, DEPLOYMENT.md)"
echo "  • 依赖文件 (requirements.txt)"
echo ""
