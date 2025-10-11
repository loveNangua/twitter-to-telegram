# 使用说明 - Twitter to Telegram Bot

## 快速开始

1. **激活虚拟环境**
   ```bash
   source venv_new/bin/activate
   ```

2. **更新配置**
   - 编辑 `bot_config.json`，填入真实的 `bot_token`、`admin_ids` 等信息。
   - 如果需要使用本地或系统代理，可调整 `proxy` 段落或环境变量。

3. **启动机器人**
   ```bash
   python bot_main.py
   ```
   程序会使用 python-telegram-bot 库的轮询模式，直接连接 Telegram 官方 API。

4. **常用命令**（在 Telegram 中输入）
   - `/start`：欢迎信息
   - `/help`：使用说明
   - `/sub username`：订阅 Twitter 用户，可一次多个
   - `/unsub username`：取消订阅
   - `/list`：查看当前订阅
   - `/stats`：查看统计信息
   - `/fetch username`：立即获取指定用户的最新推文
   - `/admin_stats` / `/admin_broadcast` / `/setinterval` 等管理员命令（需要在配置中列出管理员 ID）

## 连接测试

确认配置无误后，可运行：
```bash
python bot_main.py --test-connection
```
脚本会尝试调用 `getMe`，用于验证 Token 和网络连通性。

## 日志与排查

- 默认日志输出在控制台；如需持久化，可在 `bot_config.json` 中填入 `log_file`。
- 查看实时输出：`tail -f bot.log`（若配置了日志文件）。
- 如果 Bot 没有响应，优先确认网络代理、Token、以及机器人是否加入目标群聊并拥有发送权限。

## 维护提示

- 定期备份 `subscriptions.db` 与 `tweet_cache.db`，避免意外丢失订阅与缓存。
- 运行完毕后可执行 `deactivate` 退出虚拟环境。
- 如需运行测试或调试，可参考仓库中的 `test_*` 脚本。

