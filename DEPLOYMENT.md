# 部署指南 - Twitter to Telegram Bot

本指南介绍如何将项目部署到服务器 `188.239.16.232`，并保持数据库同步。

## 📋 部署前准备

### 1. 服务器要求
- **操作系统**: Ubuntu 20.04+ 或其他 Linux 发行版
- **Python**: 3.8+
- **RAM**: 至少 1GB
- **磁盘**: 至少 2GB 可用空间
- **网络**: 能访问 Telegram API

### 2. 本地准备
确保以下文件最新：
- ✅ `bot_config.json` - 配置文件
- ✅ `subscriptions.db` - 订阅数据库
- ✅ `tweet_cache.db` - 推文缓存数据库

## 🚀 部署步骤

### 步骤 1: 打包项目

在本地执行打包脚本：

```bash
# 运行打包脚本（自动打包代码和数据库）
./deploy_pack.sh
```

这会创建 `twitter-bot-deploy.tar.gz` 文件。

### 步骤 2: 上传到服务器

```bash
# 上传压缩包
scp twitter-bot-deploy.tar.gz root@188.239.16.232:/root/

# 或者使用指定的 SSH 密钥
scp -i ~/.ssh/your_key twitter-bot-deploy.tar.gz root@188.239.16.232:/root/
```

### 步骤 3: 登录服务器并解压

```bash
# SSH 登录服务器
ssh root@188.239.16.232

# 解压项目
cd /root
tar -xzf twitter-bot-deploy.tar.gz
cd twitter-to-telegram
```

### 步骤 4: 安装依赖

```bash
# 更新系统
apt update

# 安装 Python 和 pip（如果未安装）
apt install -y python3 python3-pip python3-venv

# 创建虚拟环境
python3 -m venv venv

# 激活虚拟环境
source venv/bin/activate

# 安装依赖
pip install -r requirements.txt

# 检查安装
pip list
```

### 步骤 5: 配置环境

```bash
# 检查配置文件
cat bot_config.json

# 验证配置
python bot_main.py --check-config

# 测试连接
python bot_main.py --test-connection
```

### 步骤 6: 创建 systemd 服务（自动启动）

创建服务文件：

```bash
nano /etc/systemd/system/twitter-bot.service
```

输入以下内容：

```ini
[Unit]
Description=Twitter to Telegram Bot
After=network.target

[Service]
Type=simple
User=root
WorkingDirectory=/root/twitter-to-telegram
Environment="PATH=/root/twitter-to-telegram/venv/bin"
ExecStart=/root/twitter-to-telegram/venv/bin/python bot_main.py
Restart=always
RestartSec=10
StandardOutput=append:/root/twitter-to-telegram/bot.log
StandardError=append:/root/twitter-to-telegram/bot_error.log

[Install]
WantedBy=multi-user.target
```

启用并启动服务：

```bash
# 重新加载 systemd
systemctl daemon-reload

# 启用开机自启动
systemctl enable twitter-bot.service

# 启动服务
systemctl start twitter-bot.service

# 查看状态
systemctl status twitter-bot.service

# 查看日志
journalctl -u twitter-bot.service -f
```

### 步骤 7: 验证运行

```bash
# 查看进程
ps aux | grep bot_main

# 查看日志
tail -f bot.log

# 测试 Bot 命令
# 在 Telegram 中发送 /start 到 Bot
```

## 🔄 日常维护

### 查看日志

```bash
# 实时日志
tail -f /root/twitter-to-telegram/bot.log

# 查看最近 100 行
tail -n 100 /root/twitter-to-telegram/bot.log

# 查看 systemd 日志
journalctl -u twitter-bot.service -n 100 -f
```

### 重启服务

```bash
# 重启 Bot
systemctl restart twitter-bot.service

# 停止 Bot
systemctl stop twitter-bot.service

# 启动 Bot
systemctl start twitter-bot.service
```

### 更新代码

```bash
# 在本地打包新版本
./deploy_pack.sh

# 上传到服务器
scp twitter-bot-deploy.tar.gz root@188.239.16.232:/root/

# 在服务器上
cd /root/twitter-to-telegram
systemctl stop twitter-bot.service
cd ..
tar -xzf twitter-bot-deploy.tar.gz
cd twitter-to-telegram
systemctl start twitter-bot.service
```

### 备份数据库

```bash
# 手动备份
cd /root/twitter-to-telegram
cp subscriptions.db subscriptions.db.backup.$(date +%Y%m%d_%H%M%S)
cp tweet_cache.db tweet_cache.db.backup.$(date +%Y%m%d_%H%M%S)

# 或使用自动备份脚本（创建定时任务）
crontab -e

# 添加每天凌晨 3 点备份
0 3 * * * cd /root/twitter-to-telegram && cp subscriptions.db subscriptions.db.backup.$(date +\%Y\%m\%d) && cp tweet_cache.db tweet_cache.db.backup.$(date +\%Y\%m\%d) && find . -name "*.backup.*" -mtime +7 -delete
```

## 🐛 故障排查

### Bot 无法启动

```bash
# 查看详细日志
journalctl -u twitter-bot.service -n 100 --no-pager

# 检查配置
python bot_main.py --check-config

# 手动运行查看错误
source venv/bin/activate
python bot_main.py
```

### 数据库锁定

```bash
# 检查数据库文件权限
ls -la *.db*

# 确保没有其他进程占用
lsof | grep subscriptions.db
lsof | grep tweet_cache.db

# 如果有残留进程，杀掉
pkill -f bot_main.py
```

### API 连接失败

```bash
# 测试 API 是否可访问
curl "http://188.239.16.232:1200/sotwe/user/elonmusk?format=json"

# 检查网络
ping 188.239.16.232

# 检查 Telegram 连接
python bot_main.py --test-connection
```

## 📊 监控

### 服务器资源监控

```bash
# CPU 和内存使用
top -p $(pgrep -f bot_main.py)

# 或使用 htop
htop -p $(pgrep -f bot_main.py)

# 磁盘使用
df -h /root/twitter-to-telegram
du -sh /root/twitter-to-telegram/*
```

### Bot 状态监控

在 Telegram 中使用管理员命令：
- `/admin_stats` - 查看全局统计
- `/stats` - 查看当前群聊统计

## 🔐 安全建议

1. **保护配置文件**
   ```bash
   chmod 600 /root/twitter-to-telegram/bot_config.json
   ```

2. **防火墙配置**
   ```bash
   # 只需要允许出站连接到 Telegram API
   # 不需要开放任何入站端口
   ```

3. **定期备份**
   - 建议每天自动备份数据库
   - 保留最近 7 天的备份

4. **日志轮转**
   ```bash
   # 创建日志轮转配置
   nano /etc/logrotate.d/twitter-bot
   ```
   
   内容：
   ```
   /root/twitter-to-telegram/bot.log {
       daily
       rotate 7
       compress
       delaycompress
       missingok
       notifempty
       create 644 root root
   }
   ```

## 📱 快速命令参考

```bash
# 启动/停止/重启
systemctl start twitter-bot
systemctl stop twitter-bot
systemctl restart twitter-bot

# 查看状态
systemctl status twitter-bot

# 查看日志（实时）
journalctl -u twitter-bot -f

# 进入项目目录
cd /root/twitter-to-telegram

# 激活虚拟环境
source venv/bin/activate

# 手动运行（调试用）
python bot_main.py

# 测试推文发送
python test_fetch_and_send.py --max-tweets 1
```

## ✅ 部署检查清单

- [ ] 服务器已安装 Python 3.8+
- [ ] 项目代码已上传并解压
- [ ] 虚拟环境已创建
- [ ] 依赖已安装
- [ ] 配置文件已正确配置
- [ ] 数据库文件已上传
- [ ] Bot Token 已配置
- [ ] 管理员 ID 已配置
- [ ] systemd 服务已创建
- [ ] 服务已启动并运行
- [ ] 已在 Telegram 中测试命令
- [ ] 日志正常输出
- [ ] 定时任务正常工作

---

部署完成后，Bot 会：
- ✅ 自动开机启动
- ✅ 崩溃后自动重启
- ✅ 定时检查推文更新
- ✅ 自动转发到订阅的群聊
