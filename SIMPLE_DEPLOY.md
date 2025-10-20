# 🚀 简单部署指南

## ⚡ 超简单 3 步部署

### 第 1 步：本地打包（1 分钟）

```bash
cd /Users/jiangzeyi/projects/twitter-to-telegram

# 清理并打包
./clean_project.sh && ./deploy_pack.sh
```

✅ 生成 `twitter-bot-deploy-XXXXXX.tar.gz` 文件

---

### 第 2 步：上传到服务器（1 分钟）

```bash
# 上传
scp twitter-bot-deploy-*.tar.gz root@188.239.16.232:/root/

# 登录服务器
ssh root@188.239.16.232

# 解压
cd /root
tar -xzf twitter-bot-deploy-*.tar.gz
cd twitter-bot-pack
```

---

### 第 3 步：服务器上操作（5 分钟）

```bash
# 部署环境（自动安装依赖）
./deploy_on_server.sh

# 激活虚拟环境
source venv/bin/activate

# 🧪 测试（会发送到管理员私聊 1844098478）
python test_fetch_and_send.py --max-tweets 1

# ✅ 测试成功后，启动服务
systemctl enable twitter-bot.service
systemctl start twitter-bot.service

# 查看日志
tail -f bot.log
```

---

## 🎯 就这么简单！

**全部命令（复制粘贴即可）:**

```bash
# ========== 本地 Mac ==========
cd /Users/jiangzeyi/projects/twitter-to-telegram
./clean_project.sh && ./deploy_pack.sh
scp twitter-bot-deploy-*.tar.gz root@188.239.16.232:/root/

# ========== 服务器 ==========
ssh root@188.239.16.232
cd /root && tar -xzf twitter-bot-deploy-*.tar.gz && cd twitter-bot-pack && ./deploy_on_server.sh
source venv/bin/activate
python test_fetch_and_send.py --max-tweets 1
# 👀 检查 Telegram 管理员私聊是否收到推文
systemctl enable twitter-bot.service && systemctl start twitter-bot.service
tail -f bot.log
```

---

## 📋 常用命令

```bash
# 查看状态
systemctl status twitter-bot

# 查看日志
tail -f bot.log

# 重启
systemctl restart twitter-bot

# 停止
systemctl stop twitter-bot
```

---

## ✅ 完成！

服务启动后会：
- ✅ 自动开机启动
- ✅ 崩溃自动重启
- ✅ 使用本地的数据库（所有订阅都在）
- ✅ 定时获取推文并发送到订阅的群聊
