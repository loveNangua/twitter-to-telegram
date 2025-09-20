# Cloudflare Worker 代理配置总结

## 配置完成时间
2025-09-20

## CF Worker 地址
https://tgbot.adorerx0107.workers.dev/

## 已修改的文件

### 1. telegram_bot.py
- 在 `setup_handlers()` 方法中添加了 CF Worker 配置
- 使用 `ApplicationBuilder` 设置 `base_url` 和 `base_file_url`

### 2. telegram_sender.py 
- 在初始化时使用 `ApplicationBuilder` 创建 Bot 实例
- 设置了 CF Worker 作为 API 端点

### 3. test_telegram_connection.py
- 添加了 CF Worker 连接测试功能
- 支持使用 CF Worker 进行 Bot 连接测试

## 配置代码示例

```python
from telegram.ext import ApplicationBuilder

# 使用 CF Worker 代理
app = ApplicationBuilder()
    .token(bot_token)
    .base_url("https://tgbot.adorerx0107.workers.dev")
    .base_file_url("https://tgbot.adorerx0107.workers.dev")
    .request(request)
    .build()
```

## 优势

1. **绕过网络限制**
   - 通过 Cloudflare 全球网络访问 Telegram API
   - 无需本地代理配置

2. **提高稳定性**
   - Cloudflare 自动选择最佳节点
   - 内置 DDoS 防护
   - 更稳定的网络连接

3. **免费使用**
   - 每天 10 万次请求免费额度
   - 对于 Bot 使用完全足够

## 注意事项

1. **请求限制**
   - Workers 免费版每天 10 万请求
   - 需要监控使用量

2. **文件大小**
   - Workers 响应体最大 25MB
   - 发送大文件时需要注意

3. **超时限制**
   - 总执行时间 30 秒
   - 适合大部分 Bot 操作

## 验证方法

### 1. 测试 Worker 可用性
```bash
curl https://tgbot.adorerx0107.workers.dev/
```

### 2. 测试 Bot API
```bash
curl -X POST "https://tgbot.adorerx0107.workers.dev/bot<YOUR_TOKEN>/getMe"
```

### 3. 运行连接测试
```bash
python test_telegram_connection.py
```

## 故障排查

如果出现连接问题：

1. 检查 Worker 是否在线
2. 确认 Bot Token 正确
3. 查看 Cloudflare 控制台的请求日志
4. 检查是否达到请求限制

## 已知问题

当前 python-telegram-bot 库在使用自定义 base_url 时可能有一些兼容性问题。
如果遇到 URL 解析错误，可以尝试：
1. 直接使用 curl 命令测试 API
2. 使用 httpx 库直接调用 API
3. 等待库更新或使用其他 Telegram Bot 库