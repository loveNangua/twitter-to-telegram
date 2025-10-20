# 🚀 快速部署指南

## 📌 部署流程概览

```
本地清理 → 打包 → 上传到服务器 → 服务器部署 → 启动运行
```

## 🎯 一键部署命令

### 1️⃣ 本地准备（在你的 Mac 上）

```bash
# 进入项目目录
cd /Users/jiangzeyi/projects/twitter-to-telegram

# 清理不需要的文件（可选，建议运行）
./clean_project.sh

# 打包部署文件（会自动包含数据库）
./deploy_pack.sh
```

执行后会生成类似 `twitter-bot-deploy-20251015_120000.tar.gz` 的文件。

### 2️⃣ 上传到服务器

```bash
# 方式 1: 使用密码
scp twitter-bot-deploy-*.tar.gz root@188.239.16.232:/root/

# 方式 2: 使用 SSH 密钥
scp -i ~/.ssh/your_key twitter-bot-deploy-*.tar.gz root@188.239.16.232:/root/
```

### 3️⃣ 服务器部署（安装环境）

```bash
# SSH 登录服务器
ssh root@188.239.16.232

# 解压并部署
cd /root
tar -xzf twitter-bot-deploy-*.tar.gz
cd twitter-bot-pack

# 运行服务器端部署脚本（只安装环境，不启动服务）
./deploy_on_server.sh
```

**注意**: 脚本会安装依赖、创建服务，但**不会自动启动**，需要先测试！

### 4️⃣ 运行测试（重要！）⚠️

```bash
# 确保在虚拟环境中
source venv/bin/activate

# 🧪 测试 1: 测试推文获取和发送（只发送 1 条测试）
python test_fetch_and_send.py --max-tweets 1

# 检查你的 Telegram 管理员私聊，应该收到推文
# 如果成功，继续测试更多

# 🧪 测试 2: 测试更多推文（可选）
python test_fetch_and_send.py --max-tweets 3

# 🧪 测试 3: 查看数据库订阅情况
python3 -c "import sqlite3; conn=sqlite3.connect('subscriptions.db'); cur=conn.cursor(); cur.execute('SELECT COUNT(DISTINCT username) FROM subscriptions'); print(f'订阅用户数: {cur.fetchone()[0]}'); cur.execute('SELECT COUNT(DISTINCT chat_id) FROM subscriptions'); print(f'订阅群聊数: {cur.fetchone()[0]}'); conn.close()"
```

### 5️⃣ 启动生产服务（测试通过后）

```bash
# ✅ 测试通过后，启动正式服务
systemctl enable twitter-bot.service    # 设置开机自启动
systemctl start twitter-bot.service     # 启动服务

# 查看状态
systemctl status twitter-bot.service

# 实时查看日志
tail -f bot.log

# 或者查看 systemd 日志
journalctl -u twitter-bot.service -f
```

## 📦 打包内容说明

打包后的文件包括：

### ✅ 核心代码
- `bot_main.py` - 主程序
- `bot_config.py` - 配置管理
- `telegram_bot.py` - Bot 核心
- `telegram_sender.py` - 消息发送
- `twitter_fetcher.py` - 推文获取（使用新 API）
- `TwitterToTelegramConverter.py` - 推文转换
- `subscription_manager.py` - 订阅管理
- `media_worker.py` - 媒体处理
- `smart_media_downloader.py` - 智能下载

### ✅ 数据库（保持数据一致性）
- `subscriptions.db` - 订阅数据
- `tweet_cache.db` - 推文缓存

### ✅ 配置和文档
- `bot_config.json` - 运行配置
- `requirements.txt` - 依赖列表
- `README.md` - 项目说明
- `USAGE.md` - 使用说明
- `DEPLOYMENT.md` - 详细部署文档

### ✅ 辅助脚本
- `test_fetch_and_send.py` - 测试脚本
- `deploy_on_server.sh` - 服务器端部署脚本

### ❌ 不包含（已清理）
- ~~`CFScraper.py`~~ - 已废弃
- ~~日志文件~~ - 服务器重新生成
- ~~临时文件~~ - 不需要
- ~~SQL 脚本~~ - 维护脚本，不部署
- ~~venv/~~ - 虚拟环境，服务器重建

## 🔍 验证部署

### 在服务器上验证

```bash
# 1. 检查文件
ls -lh /root/twitter-bot-pack/

# 2. 检查配置
cd /root/twitter-bot-pack
cat bot_config.json

# 3. 检查数据库
python3 -c "import sqlite3; conn=sqlite3.connect('subscriptions.db'); print('订阅数:', conn.execute('SELECT COUNT(*) FROM subscriptions').fetchone()[0])"

# 4. 测试 API 连接
curl "http://188.239.16.232:1200/sotwe/user/elonmusk?format=json" | head -20

# 5. 测试 Bot 连接
source venv/bin/activate
python bot_main.py --test-connection

# 6. 快速测试发送（会发送到管理员）
python test_fetch_and_send.py --max-tweets 1
```

## 🎛️ 服务管理命令

```bash
# 启动服务
systemctl start twitter-bot.service

# 停止服务
systemctl stop twitter-bot.service

# 重启服务
systemctl restart twitter-bot.service

# 查看状态
systemctl status twitter-bot.service

# 查看实时日志
journalctl -u twitter-bot.service -f

# 或查看文件日志
tail -f /root/twitter-bot-pack/bot.log
```

## 🔄 更新部署

当本地代码有更新时：

```bash
# 1. 本地打包新版本
cd /Users/jiangzeyi/projects/twitter-to-telegram
./deploy_pack.sh

# 2. 上传到服务器
scp twitter-bot-deploy-*.tar.gz root@188.239.16.232:/root/

# 3. 在服务器上更新
ssh root@188.239.16.232
systemctl stop twitter-bot.service
cd /root
tar -xzf twitter-bot-deploy-*.tar.gz
cd twitter-bot-pack
source venv/bin/activate
pip install -r requirements.txt  # 更新依赖
systemctl start twitter-bot.service
```

## 💡 常见问题

### Q: 数据库会丢失吗？
A: 不会。部署时会：
- ✅ 打包时包含本地数据库
- ✅ 服务器运行后实时更新数据库
- ✅ 更新部署时，数据库会被新版本覆盖（包含最新订阅）

### Q: 如何备份服务器数据库？
A: 在服务器上运行：
```bash
cd /root/twitter-bot-pack
cp subscriptions.db subscriptions.db.backup.$(date +%Y%m%d)
cp tweet_cache.db tweet_cache.db.backup.$(date +%Y%m%d)
```

### Q: 如何查看订阅统计？
A: 在 Telegram 中发送命令：
- `/admin_stats` - 查看全局统计

### Q: Bot 崩溃了怎么办？
A: systemd 会自动重启（10秒后），查看日志：
```bash
journalctl -u twitter-bot.service -n 100
```

## 📞 快速命令参考

```bash
# 本地
./clean_project.sh                    # 清理临时文件
./deploy_pack.sh                      # 打包部署文件

# 服务器
systemctl restart twitter-bot         # 重启服务
tail -f bot.log                       # 查看日志
python test_fetch_and_send.py         # 测试推文发送
```

---

✅ 按照这个指南，你的 Bot 会在服务器上稳定运行，自动开机启动，崩溃自动重启！
