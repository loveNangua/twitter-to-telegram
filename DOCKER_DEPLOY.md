# 🐳 Docker 部署指南

## 🌟 为什么使用 Docker？

✅ **更简单** - 一键启动，无需配置 Python 环境  
✅ **更干净** - 环境隔离，不污染系统  
✅ **更稳定** - 自动重启，崩溃自愈  
✅ **更易迁移** - 随时迁移到其他服务器  
✅ **更易更新** - 重新构建即可  

## ⚡ 快速部署（3 步完成）

### 第 1 步：本地打包 📦

```bash
cd /Users/jiangzeyi/projects/twitter-to-telegram

# 清理项目（可选）
./clean_project.sh

# 打包 Docker 部署文件
./deploy_docker.sh
```

✅ 生成 `twitter-bot-docker-YYYYMMDD_HHMMSS.tar.gz`

---

### 第 2 步：上传到服务器 🚀

```bash
# 上传
scp twitter-bot-docker-*.tar.gz root@188.239.16.232:/root/

# 登录服务器
ssh root@188.239.16.232

# 解压
cd /root
tar -xzf twitter-bot-docker-*.tar.gz
cd twitter-bot-docker-deploy
```

---

### 第 3 步：测试并启动 🧪

```bash
# 在服务器上

# 🧪 测试运行（发送到管理员私聊）
./test_on_server.sh

# ✅ 测试通过后，启动生产服务
./start_production.sh

# 📋 查看日志
docker-compose logs -f
```

---

## 📋 Docker 版本 vs 传统部署

| 特性 | Docker 版本 | 传统部署 |
|------|------------|---------|
| 安装难度 | ⭐ 简单 | ⭐⭐⭐ 较复杂 |
| 环境隔离 | ✅ 完全隔离 | ❌ 依赖系统 |
| 自动重启 | ✅ 内置 | ⚠️ 需配置 systemd |
| 迁移难度 | ⭐ 非常简单 | ⭐⭐⭐ 较复杂 |
| 资源占用 | 轻微增加（~50MB） | 最少 |
| 更新速度 | ⭐ 快速 | ⭐⭐ 中等 |

**推荐**: 🐳 使用 Docker（除非服务器资源极度受限）

---

## 🛠️ 服务器端详细操作

### 安装 Docker（如果未安装）

```bash
# Ubuntu/Debian
curl -fsSL https://get.docker.com | sh
systemctl enable docker
systemctl start docker

# 安装 Docker Compose
apt install -y docker-compose

# 验证安装
docker --version
docker-compose --version
```

### 测试运行

```bash
cd /root/twitter-bot-docker-deploy

# 方式 1: 使用测试脚本（推荐）
./test_on_server.sh

# 方式 2: 手动测试
docker-compose build
docker-compose run --rm twitter-bot python test_fetch_and_send.py --max-tweets 1 --config /app/data/bot_config.json
```

检查 Telegram 管理员私聊，应该收到测试推文。

### 启动生产服务

```bash
# 启动（后台运行）
./start_production.sh

# 或手动启动
docker-compose up -d
```

---

## 📊 管理命令

### 查看状态

```bash
# 查看容器状态
docker-compose ps

# 查看资源使用
docker stats twitter-to-telegram-bot

# 查看日志（实时）
docker-compose logs -f

# 查看最近 100 行日志
docker-compose logs --tail=100
```

### 控制服务

```bash
# 停止
docker-compose down

# 重启
docker-compose restart

# 启动
docker-compose up -d

# 强制重新创建
docker-compose up -d --force-recreate
```

### 进入容器

```bash
# 进入容器执行命令
docker-compose exec twitter-bot bash

# 在容器内查看数据库
docker-compose exec twitter-bot python3 -c "import sqlite3; conn=sqlite3.connect('/app/data/subscriptions.db'); print('订阅数:', conn.execute('SELECT COUNT(*) FROM subscriptions').fetchone()[0])"
```

### 更新代码

```bash
# 本地打包新版本
./deploy_docker.sh

# 上传到服务器
scp twitter-bot-docker-*.tar.gz root@188.239.16.232:/root/

# 服务器上更新
cd /root
tar -xzf twitter-bot-docker-*.tar.gz
cd twitter-bot-docker-deploy

# 停止旧服务
docker-compose down

# 重新构建并启动
docker-compose build --no-cache
docker-compose up -d

# 查看日志
docker-compose logs -f
```

---

## 💾 数据持久化

### 数据存储位置

所有数据存储在宿主机：
```
twitter-bot-docker-deploy/
├── subscriptions.db         ← 订阅数据
├── tweet_cache.db          ← 推文缓存
├── bot_config.json         ← 配置文件
└── logs/                   ← 日志目录
```

### 备份数据

```bash
cd /root/twitter-bot-docker-deploy

# 备份数据库
cp subscriptions.db subscriptions.db.backup.$(date +%Y%m%d)
cp tweet_cache.db tweet_cache.db.backup.$(date +%Y%m%d)

# 打包备份
tar -czf backup-$(date +%Y%m%d).tar.gz *.db bot_config.json
```

---

## 🐛 故障排查

### 容器无法启动

```bash
# 查看详细日志
docker-compose logs twitter-bot

# 检查配置
docker-compose run --rm twitter-bot python bot_main.py --check-config --config /app/data/bot_config.json

# 检查容器状态
docker ps -a | grep twitter
```

### 测试失败

```bash
# 进入容器调试
docker-compose run --rm twitter-bot bash

# 在容器内测试
python test_fetch_and_send.py --max-tweets 1 --config /app/data/bot_config.json
```

### 数据库锁定

```bash
# 停止容器
docker-compose down

# 等待几秒
sleep 5

# 重新启动
docker-compose up -d
```

---

## 📱 快速命令参考

```bash
# 构建和启动
docker-compose up -d --build      # 构建并后台启动
docker-compose down               # 停止并删除容器
docker-compose restart            # 重启

# 日志
docker-compose logs -f            # 实时日志
docker-compose logs --tail=100    # 最近100行

# 测试
./test_on_server.sh              # 测试脚本
./start_production.sh            # 启动生产
./stop_service.sh                # 停止服务
```

---

## ✅ 推荐部署流程

```bash
# 1. 上传并解压
scp twitter-bot-docker-*.tar.gz root@188.239.16.232:/root/
ssh root@188.239.16.232
cd /root && tar -xzf twitter-bot-docker-*.tar.gz && cd twitter-bot-docker-deploy

# 2. 测试
./test_on_server.sh

# 3. 启动（测试成功后）
./start_production.sh

# 4. 监控
docker-compose logs -f
```

🎉 就这么简单！
