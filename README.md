# Twitter to Telegram Bot

一个功能完整的Telegram机器人，支持订阅Twitter用户并自动转发推文到Telegram群聊。每个群聊都有独立的订阅列表，支持群聊隔离。

## 功能特性

### 🤖 订阅管理
- **群聊隔离**: 每个群聊都有独立的订阅列表
- **批量操作**: 支持一次订阅/取消多个用户
- **订阅限制**: 防止订阅数量过多影响性能
- **数据持久化**: 订阅数据自动保存，重启不丢失

### 📱 推文转发
- **自动获取**: 定时检查订阅用户的最新推文
- **智能过滤**: 只推送新推文，避免重复
- **媒体支持**: 支持图片、视频、GIF等媒体文件
- **格式优化**: 推文格式针对Telegram优化

### 🛡️ 管理功能
- **管理员权限**: 支持设置管理员用户
- **全局统计**: 查看订阅和推送统计
- **系统广播**: 管理员可发送系统通知
- **错误处理**: 完善的错误处理和重试机制

## 安装步骤

### 1. 克隆项目
```bash
git clone <your-repo-url>
cd twitter-to-telegram
```

### 2. 安装依赖
```bash
pip install -r requirements.txt
```

### 3. 初始化配置
```bash
python bot_main.py --setup
```

按提示输入以下信息：
- **Telegram Bot Token**: 从 [@BotFather](https://t.me/BotFather) 获取
- **检查间隔**: 检查新推文的间隔时间（秒）
- **管理员ID**: Telegram用户ID（可选）

### 4. 检查配置
```bash
python bot_main.py --check-config
```

### 5. 测试连接
```bash
python bot_main.py --test-connection
```

### 6. 启动Bot
```bash
python bot_main.py
```

## 使用说明

### Bot命令

#### 基础命令
- `/start` - 显示欢迎信息和基本说明
- `/help` - 显示详细帮助信息

#### 订阅管理
- `/sub 用户名1 用户名2 ...` - 订阅Twitter用户
- `/unsub 用户名1 用户名2 ...` - 取消订阅Twitter用户
- `/list` - 查看当前群聊的订阅列表
- `/stats` - 查看当前群聊的订阅统计

#### 管理员命令（需要管理员权限）
- `/admin_stats` - 查看全局统计信息
- `/admin_broadcast 消息内容` - 向所有群聊发送系统通知

### 使用示例

```
# 订阅单个用户
/sub elonmusk

# 订阅多个用户
/sub elonmusk bitcoin ethereum

# 查看订阅列表
/list

# 取消订阅
/unsub elonmusk

# 查看统计
/stats
```

## 配置说明

### 配置文件 (`bot_config.json`)

```json
{
  "bot_token": "YOUR_BOT_TOKEN_HERE",
  "twitter_api_url": "http://188.239.16.232:1200/sotwe/user",
  "check_interval": 300,
  "max_video_size_mb": 50,
  "max_subscriptions_per_chat": 100,
  "admin_ids": [123456789],
  "enable_logging": true,
  "log_level": "INFO",
  "temp_dir": "temp_media",
  "subscriptions_file": "subscriptions.json",
  "tweet_cache_file": "tweet_cache.json",
  "max_concurrent_fetches": 10,
  "retry_attempts": 3,
  "retry_delay": 5,
  "rate_limit_delay": 1
}
```

### 配置项说明

| 配置项 | 类型 | 默认值 | 说明 |
|--------|------|--------|------|
| `bot_token` | string | - | Telegram Bot Token |
| `twitter_api_url` | string | http://188.239.16.232:1200/sotwe/user | Twitter API 基础 URL（RSS Hub） |
| `check_interval` | int | 300 | 检查新推文的间隔（秒） |
| `max_video_size_mb` | int | 50 | 视频文件大小限制（MB） |
| `max_subscriptions_per_chat` | int | 100 | 每个群聊最大订阅数 |
| `admin_ids` | array | [] | 管理员Telegram用户ID列表 |
| `enable_logging` | bool | true | 是否启用日志记录 |
| `log_level` | string | "INFO" | 日志级别 |
| `temp_dir` | string | "temp_media" | 临时文件目录 |
| `subscriptions_file` | string | "subscriptions.json" | 订阅数据文件 |
| `tweet_cache_file` | string | "tweet_cache.json" | 推文缓存文件 |
| `max_concurrent_fetches` | int | 10 | 最大并发获取数 |
| `retry_attempts` | int | 3 | 重试次数 |
| `retry_delay` | int | 5 | 重试延迟（秒） |
| `rate_limit_delay` | float | 1.0 | 速率限制延迟（秒） |

## 文件结构

```
twitter-to-telegram/
├── bot_main.py                 # 主运行文件
├── bot_config.py              # 配置管理
├── subscription_manager.py    # 订阅管理
├── telegram_bot.py           # Telegram Bot核心
├── telegram_sender.py        # 消息发送器
├── twitter_fetcher.py        # Twitter数据获取
├── TwitterToTelegramConverter.py  # 推文转换器
├── CFScraper.py              # Twitter爬虫
├── requirements.txt          # 依赖列表
├── README.md                # 说明文档
├── bot_config.json          # 配置文件（自动生成）
├── subscriptions.json       # 订阅数据（自动生成）
└── tweet_cache.json         # 推文缓存（自动生成）
```

## 常见问题

### Q: Bot无法发送消息到群组？
A: 请确保：
1. Bot已被添加到群组
2. Bot有发送消息的权限
3. 如果是私有群组，Bot需要被设为管理员

### Q: 推文获取失败？
A: 可能的原因：
1. Twitter用户名不存在或账号被保护
2. 网络连接问题
3. 请求过于频繁被限制

### Q: 如何设置管理员？
A: 在配置文件中添加Telegram用户ID到 `admin_ids` 数组，或使用 `--setup` 重新配置。

### Q: 如何获取Telegram用户ID？
A: 
1. 向 [@userinfobot](https://t.me/userinfobot) 发送消息
2. 或者查看Bot日志中的用户信息

### Q: 推文重复发送？
A: Bot使用推文缓存避免重复，如果遇到此问题：
1. 检查 `tweet_cache.json` 文件是否正常
2. 重启Bot让缓存重新加载

## 高级功能

### 命令行参数

```bash
# 查看帮助
python bot_main.py --help

# 使用自定义配置文件
python bot_main.py --config my_config.json

# 详细日志输出
python bot_main.py --verbose

# 初始化设置
python bot_main.py --setup

# 检查配置
python bot_main.py --check-config

# 测试Bot连接
python bot_main.py --test-connection
```

### 日志管理

Bot支持详细的日志记录，日志级别可配置：
- `DEBUG`: 详细调试信息
- `INFO`: 一般信息（默认）
- `WARNING`: 警告信息
- `ERROR`: 错误信息
- `CRITICAL`: 严重错误

### 性能优化

1. **并发控制**: 通过 `max_concurrent_fetches` 控制并发数
2. **速率限制**: 通过 `rate_limit_delay` 避免过快请求
3. **缓存机制**: 智能推文缓存避免重复处理
4. **内存管理**: 自动清理过期缓存和临时文件

## 开发说明

### 项目架构

- **bot_main.py**: 主入口，管理所有组件的生命周期
- **BotConfig**: 配置管理，支持验证和属性访问
- **SubscriptionManager**: 订阅数据的增删改查和持久化
- **TwitterSubscriptionBot**: Telegram Bot核心，处理用户交互
- **TelegramSender**: 消息发送组件，处理各种媒体类型
- **TwitterFetcher**: Twitter数据获取，支持缓存和过滤
- **TweetScheduler**: 定时任务调度器，协调获取和推送

### 扩展开发

1. **添加新命令**: 在 `TwitterSubscriptionBot` 类中添加命令处理方法
2. **自定义过滤**: 修改 `TwitterFetcher` 中的过滤逻辑
3. **新的数据源**: 实现新的获取器继承相同接口
4. **存储后端**: 替换文件存储为数据库存储

## 许可证

本项目采用 MIT 许可证，详见 LICENSE 文件。

## 贡献

欢迎提交Issue和Pull Request！

## 联系

如有问题或建议，请通过以下方式联系：
- GitHub Issues
- Email: your-email@example.com
