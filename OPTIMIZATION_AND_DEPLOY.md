# 🚀 性能优化完成 & 部署指南

## ✅ 已完成的优化

### 1. 配置优化 (`bot_config.json`)

| 配置项 | 优化前 | 优化后 | 效果 |
|--------|--------|--------|------|
| `max_concurrent_fetches` | 5 | **3** | 降低API服务器负载 |
| `api_request_delay` | 未设置 | **1.0秒** | 避免API限流 |
| `max_cache_users` | 1000 | **500** | 减少内存占用 ~50MB |
| `sliding_window_size` | 100 | **50** | 每用户节省 ~1KB |

### 2. 数据库优化

#### tweet_cache.db
```sql
✅ idx_tweet_state_last_updated     -- 查询最近更新的用户
✅ idx_tweet_state_user_updated     -- 用户+时间组合查询
```

#### subscriptions.db
```sql
✅ idx_subscriptions_username       -- 按用户名查询
✅ idx_subscriptions_chat_id        -- 按群聊查询
✅ idx_subscriptions_chat_user      -- 群聊+用户组合查询
```

### 3. 预期优化效果

| 指标 | 优化前 | 优化后 | 改善 |
|------|--------|--------|------|
| **API服务器CPU** | ~25% | ~15-18% | ⬇️ 降低30% |
| **本地内存** | ~145MB | ~100MB | ⬇️ 降低31% |
| **数据库查询** | 基准 | +10-20% | ⬆️ 提升20% |
| **并发请求** | 5个 | 3个 | ⬇️ 更温和 |

---

## 📦 部署到 188.239.16.232 服务器

### 方案选择

#### 选项 A: 传统部署（推荐）✅
```bash
# 本地打包
./deploy_pack.sh

# 上传到服务器
scp twitter-bot-deploy-*.tar.gz root@188.239.16.232:/root/

# 服务器上部署
ssh root@188.239.16.232
cd /root && tar -xzf twitter-bot-deploy-*.tar.gz
cd twitter-bot-pack
./deploy_on_server.sh
```

**优点**: 熟悉、稳定、容易调试
**缺点**: 需要手动配置环境

#### 选项 B: Docker部署
```bash
# 本地打包 Docker 版本
./deploy_docker.sh

# 上传并部署
scp twitter-bot-docker-*.tar.gz root@188.239.16.232:/root/
ssh root@188.239.16.232
cd /root && tar -xzf twitter-bot-docker-*.tar.gz
cd twitter-bot-docker-deploy
./start_production.sh
```

**优点**: 环境隔离、易迁移
**缺点**: 需要 Docker 环境

---

## 🔧 部署前检查清单

### 1. 配置文件检查
```bash
# 检查配置是否正确
python bot_main.py --check-config

# 测试连接
python bot_main.py --test-connection
```

### 2. 数据库检查
```bash
# 检查数据库大小
ls -lh *.db

# 验证索引
sqlite3 tweet_cache.db "SELECT name FROM sqlite_master WHERE type='index' AND tbl_name='tweet_state';"
sqlite3 subscriptions.db "SELECT name FROM sqlite_master WHERE type='index' AND tbl_name='subscriptions';"
```

### 3. 代码检查
```bash
# 检查是否有未提交的更改
git status

# 查看最近的改动
git diff
```

---

## 📋 详细部署步骤（推荐方案A）

### 第 1 步: 本地准备
```bash
cd /Users/jiangzeyi/projects/twitter-to-telegram

# 1. 清理项目
./clean_project.sh

# 2. 打包部署文件（包含优化后的配置和数据库）
./deploy_pack.sh
```

### 第 2 步: 上传到服务器
```bash
# 上传打包文件
scp twitter-bot-deploy-*.tar.gz root@188.239.16.232:/root/

# 登录服务器
ssh root@188.239.16.232
```

### 第 3 步: 服务器部署
```bash
# 停止旧服务（如果正在运行）
systemctl stop twitter-bot || true

# 备份旧数据（可选但推荐）
if [ -d /root/twitter-to-telegram ]; then
    mv /root/twitter-to-telegram /root/twitter-to-telegram.backup.$(date +%Y%m%d_%H%M%S)
fi

# 解压新版本
cd /root
tar -xzf twitter-bot-deploy-*.tar.gz
cd twitter-bot-pack

# 执行部署脚本（会自动安装依赖、创建服务）
./deploy_on_server.sh
```

### 第 4 步: 测试运行
```bash
# 激活虚拟环境
source venv/bin/activate

# 🧪 测试运行（发送到管理员私聊）
python test_fetch_and_send.py --max-tweets 1

# 👀 检查 Telegram 是否收到测试推文
```

### 第 5 步: 启动生产服务
```bash
# ✅ 测试成功后，启动服务
systemctl enable twitter-bot.service
systemctl start twitter-bot.service

# 查看状态
systemctl status twitter-bot.service

# 查看实时日志
tail -f bot.log
```

---

## 📊 部署后验证

### 1. 检查服务状态
```bash
# 查看服务是否运行
systemctl status twitter-bot

# 查看进程
ps aux | grep bot_main.py

# 查看资源使用
top -p $(pgrep -f bot_main.py)
```

### 2. 监控性能
```bash
# CPU 使用率（应该 < 15%）
top -bn1 | grep "Cpu(s)"

# 内存使用（应该 ~100MB）
ps aux --sort=-%mem | grep bot_main | head -1

# 数据库大小
du -h /root/twitter-to-telegram/*.db
```

### 3. 检查日志
```bash
# 查看最近的日志
tail -n 100 /root/twitter-to-telegram/bot.log

# 查看错误日志
grep ERROR /root/twitter-to-telegram/bot.log | tail -20

# 实时监控
tail -f /root/twitter-to-telegram/bot.log
```

---

## 🔄 常用运维命令

### 服务管理
```bash
# 启动
systemctl start twitter-bot

# 停止
systemctl stop twitter-bot

# 重启
systemctl restart twitter-bot

# 查看状态
systemctl status twitter-bot

# 查看日志
journalctl -u twitter-bot -f
```

### 性能监控
```bash
# CPU 和内存
htop -p $(pgrep -f bot_main.py)

# 网络连接
netstat -anp | grep bot_main

# 磁盘使用
df -h
du -sh /root/twitter-to-telegram/*
```

### 数据库维护
```bash
# 备份数据库
cd /root/twitter-to-telegram
cp tweet_cache.db tweet_cache.db.backup.$(date +%Y%m%d)
cp subscriptions.db subscriptions.db.backup.$(date +%Y%m%d)

# 压缩数据库（可选，会暂时停止服务）
systemctl stop twitter-bot
sqlite3 tweet_cache.db "VACUUM;"
sqlite3 subscriptions.db "VACUUM;"
systemctl start twitter-bot

# 查看数据库统计
sqlite3 tweet_cache.db "SELECT COUNT(*) FROM tweet_state;"
sqlite3 subscriptions.db "SELECT COUNT(*) FROM subscriptions;"
```

---

## 🆘 故障排查

### 问题 1: 服务无法启动
```bash
# 检查配置
python bot_main.py --check-config

# 查看详细错误
journalctl -u twitter-bot -n 50 --no-pager

# 手动运行查看错误
source venv/bin/activate
python bot_main.py
```

### 问题 2: CPU 使用率过高
```bash
# 检查配置（确认优化已生效）
grep "max_concurrent_fetches\|api_request_delay" bot_config.json

# 进一步降低并发
# 修改 bot_config.json: max_concurrent_fetches = 2

# 重启服务
systemctl restart twitter-bot
```

### 问题 3: 内存占用过高
```bash
# 检查缓存配置
grep "max_cache_users\|sliding_window_size" bot_config.json

# 手动清理
python3 -c "
import sqlite3
conn = sqlite3.connect('tweet_cache.db')
conn.execute('DELETE FROM tweet_state WHERE last_updated < date('now', '-30 days')')
conn.commit()
"

# 重启服务
systemctl restart twitter-bot
```

### 问题 4: API 503 错误过多
```bash
# 增加请求延迟
# 修改 bot_config.json: api_request_delay = 2.0

# 减少并发
# 修改 bot_config.json: max_concurrent_fetches = 2

# 重启服务
systemctl restart twitter-bot
```

---

## 📈 性能基准

### 预期指标（150个订阅用户）

| 指标 | 目标值 | 监控方法 |
|------|--------|---------|
| CPU使用率 | < 15% | `top -p $(pgrep -f bot_main)` |
| 内存占用 | ~100MB | `ps aux | grep bot_main` |
| API服务器CPU | < 18% | 服务器上 `top` |
| 轮询耗时 | < 100秒 | 查看日志 |
| 数据库大小 | < 1MB | `ls -lh *.db` |

### 性能告警阈值

| 指标 | 警告 | 严重 | 处理方法 |
|------|------|------|---------|
| CPU | > 20% | > 30% | 降低并发、增加延迟 |
| 内存 | > 150MB | > 200MB | 减少缓存用户数 |
| API 503 | > 10/分钟 | > 20/分钟 | 增加请求延迟 |

---

## ✅ 部署完成确认

部署完成后，确认以下项目：

- [ ] 服务正常运行 (`systemctl status twitter-bot`)
- [ ] 能收到测试推文
- [ ] CPU 使用率 < 15%
- [ ] 内存占用 ~100MB
- [ ] 日志无错误
- [ ] 数据库索引已创建
- [ ] 配置优化已生效
- [ ] 自动重启已配置
- [ ] 备份策略已设置

---

## 📞 技术支持

如遇问题，可以：

1. **查看日志**: `tail -f /root/twitter-to-telegram/bot.log`
2. **检查配置**: `python bot_main.py --check-config`
3. **性能分析**: `python3 analyze_simple.py`
4. **手动测试**: `python test_fetch_and_send.py`

---

**优化完成时间**: 2025-10-15
**部署目标服务器**: 188.239.16.232
**预期性能提升**: CPU ⬇️30%, 内存 ⬇️31%, 查询速度 ⬆️20%
