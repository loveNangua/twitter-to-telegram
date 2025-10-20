# ⚡ 一键部署指南

## 🎯 完整部署流程（3 步完成）

### 第 1 步：本地打包 📦

```bash
cd /Users/jiangzeyi/projects/twitter-to-telegram

# 清理不需要的文件（可选但推荐）
./clean_project.sh

# 打包部署文件
./deploy_pack.sh
```

✅ 会生成 `twitter-bot-deploy-YYYYMMDD_HHMMSS.tar.gz`

---

### 第 2 步：上传并部署到服务器 🚀

```bash
# 上传
scp twitter-bot-deploy-*.tar.gz root@188.239.16.232:/root/

# 登录服务器
ssh root@188.239.16.232

# 解压并部署
cd /root
tar -xzf twitter-bot-deploy-*.tar.gz
cd twitter-bot-pack
./deploy_on_server.sh
```

✅ 会自动安装环境、依赖，创建服务（但不启动）

---

### 第 3 步：测试并启动 🧪

在服务器上：

```bash
# 激活虚拟环境
source venv/bin/activate

# 🧪 测试推文获取（发送到管理员私聊）
python test_fetch_and_send.py --max-tweets 1

# ✅ 测试成功后，启动生产服务
systemctl enable twitter-bot.service
systemctl start twitter-bot.service

# 查看状态
systemctl status twitter-bot.service

# 查看日志
tail -f bot.log
```

---

## 📋 打包的文件（精简版）

### ✅ 会打包
- **核心代码** (9 个 .py 文件)
- **数据库** (subscriptions.db, tweet_cache.db)
- **配置** (bot_config.json)
- **文档** (README.md, USAGE.md)
- **依赖** (requirements.txt)

### ❌ 不会打包
- ~~日志文件~~ (.log)
- ~~临时文件~~ (testfile, cache.db)
- ~~SQL 脚本~~ (.sql)
- ~~旧脚本~~ (CFScraper.py, send_test_message.py)
- ~~虚拟环境~~ (venv/)
- ~~Python 缓存~~ (__pycache__/)
- ~~IDE 配置~~ (.vscode/, .idea/, .claude/)

---

## ⚠️ 重要提醒

1. **数据库会被带到服务器**
   - ✅ 本地的所有订阅会保留
   - ✅ 推文缓存会保留（避免重复发送）

2. **测试脚本不影响数据库**
   - ✅ `test_fetch_and_send.py` 只读数据库
   - ✅ 不会更新缓存
   - ✅ 可以多次运行测试

3. **生产服务启动后**
   - ✅ 会正常写入缓存
   - ✅ 会按订阅群聊发送推文
   - ✅ 自动开机启动

---

## 🆘 快速命令

```bash
# 本地
./clean_project.sh                          # 清理项目
./deploy_pack.sh                            # 打包
scp twitter-bot-deploy-*.tar.gz root@188.239.16.232:/root/  # 上传

# 服务器
ssh root@188.239.16.232                     # 登录
cd /root && tar -xzf twitter-bot-deploy-*.tar.gz && cd twitter-bot-pack  # 解压
./deploy_on_server.sh                       # 部署
source venv/bin/activate                    # 激活环境
python test_fetch_and_send.py --max-tweets 1  # 测试
systemctl start twitter-bot.service         # 启动（测试通过后）
tail -f bot.log                             # 查看日志
```

---

✅ 按照这个流程，你可以安全地测试后再投入生产！
