import asyncio
import logging
from typing import Dict, List, Optional
from datetime import datetime
from telegram import Update, Bot, BotCommand, BotCommandScopeChat
from telegram.ext import Application, CommandHandler, ContextTypes, MessageHandler, filters
from telegram.constants import ParseMode
from telegram.error import TelegramError
from telegram.request import HTTPXRequest

from subscription_manager import SubscriptionManager
from telegram_sender import TelegramSender
from TwitterToTelegramConverter import TwitterToTelegramConverter
from bot_config import BotConfig

logger = logging.getLogger(__name__)


class TwitterSubscriptionBot:
    """Twitter订阅机器人"""
    
    def __init__(self, config: BotConfig):
        self.config = config
        self.subscription_manager = SubscriptionManager(config.subscriptions_file)
        self.telegram_sender = TelegramSender(config)
        
        self.twitter_converter = TwitterToTelegramConverter(
            max_video_size_mb=config.max_video_size_mb
        )
        self.application = None
        self.bot_info = None
        self._stop_event: Optional[asyncio.Event] = None
        self._health_check_task: Optional[asyncio.Task] = None
        self._last_update_time: Optional[datetime] = None
        # 当健康检查发现长时间没有更新时请求重启轮询
        self._restart_requested: bool = False
    
    async def initialize(self):
        """初始化机器人"""
        # 测试Bot连接
        if not await self.telegram_sender.test_connection():
            raise Exception("Bot连接失败，请检查Token")
        
        # 创建 Application
        if not self.application:
            self._create_application()
        
        # 初始化 Application，确保后续可以安全访问 bot 实例
        await self.application.initialize()

        # 获取Bot信息
        self.bot_info = await self.application.bot.get_me()
        logger.info(f"Bot已连接: @{self.bot_info.username}")
        
        # 设置Bot命令菜单
        await self.setup_bot_commands(self.application.bot)
    
    async def setup_bot_commands(self, bot: Bot):
        """设置Bot命令菜单"""
        try:
            # 定义普通用户命令
            user_commands = [
                BotCommand("start", "开始使用机器人"),
                BotCommand("help", "显示帮助信息"),
                BotCommand("sub", "订阅Twitter用户"),
                BotCommand("unsub", "取消订阅Twitter用户"),
                BotCommand("list", "查看订阅列表"),
                BotCommand("index", "查看订阅索引(用于搜索)"),
                BotCommand("stats", "查看统计信息"),
                BotCommand("fetch", "手动获取推文"),
            ]
            
            # 设置普通用户命令
            await bot.set_my_commands(user_commands)
            logger.info("Bot命令菜单已设置")
            
            # 为管理员设置额外的命令
            if self.config.admin_ids:
                admin_commands = user_commands + [
                    BotCommand("admin_stats", "全局统计信息（管理员）"),
                    BotCommand("admin_broadcast", "全局广播（管理员）"),
                    BotCommand("setinterval", "设置轮询间隔（管理员）"),
                    BotCommand("setbatch", "设置批处理大小（管理员）"),
                    BotCommand("dynamic", "动态轮询设置（管理员）"),
                ]
                
                # 为每个管理员设置管理员命令
                for admin_id in self.config.admin_ids:
                    try:
                        scope = BotCommandScopeChat(chat_id=admin_id)
                        await bot.set_my_commands(admin_commands, scope=scope)
                        logger.info(f"已为管理员 {admin_id} 设置管理员命令")
                    except Exception as e:
                        logger.warning(f"无法为管理员 {admin_id} 设置命令: {e}")
                        
        except Exception as e:
            logger.error(f"设置Bot命令菜单失败: {e}")
    
    async def _safe_reply(self, update: Update, text: str, parse_mode: Optional[ParseMode] = None,
                          disable_web_page_preview: bool = False, reply_markup=None):
        """安全回复：处理限流并自动重试一次"""
        from telegram.error import RetryAfter, BadRequest
        import re
        try:
            await update.message.reply_text(
                text,
                parse_mode=parse_mode,
                disable_web_page_preview=disable_web_page_preview,
                reply_markup=reply_markup
            )
        except RetryAfter as e:
            wait = int(getattr(e, 'retry_after', 0) or 0)
            if wait <= 0:
                wait = 2
            logger.warning(f"命令回复被限流，{wait}s后重试")
            await asyncio.sleep(wait + 1)
            await update.message.reply_text(
                text,
                parse_mode=parse_mode,
                disable_web_page_preview=disable_web_page_preview,
                reply_markup=reply_markup
            )
        except BadRequest as e:
            m = re.search(r"Retry in (\d+) seconds?", str(e))
            if m:
                wait = int(m.group(1))
                logger.warning(f"命令回复被限流（{wait}s），等待后重试")
                await asyncio.sleep(wait + 1)
                await update.message.reply_text(
                    text,
                    parse_mode=parse_mode,
                    disable_web_page_preview=disable_web_page_preview,
                    reply_markup=reply_markup
                )
            else:
                raise
    
    async def start_command(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        """处理 /start 命令"""
        try:
            # 更新最后接收消息的时间
            self._last_update_time = datetime.now()
            
            chat_id = update.effective_chat.id
            chat_type = update.effective_chat.type
            user = update.effective_user
            
            # 添加调试日志
            logger.info(f"✅ 收到 /start 命令，用户: {user.id} (@{user.username}), 群聊: {chat_id}, 类型: {chat_type}")
            
            welcome_message = (
                f"🤖 *Twitter 订阅机器人* @{self.bot_info.username}\n\n"
                "我可以帮你订阅Twitter用户，并将他们的推文转发到这里。\n\n"
                "*可用命令:*\n"
                "• `/sub` 或 `/subscribe` - 订阅用户\n"
                "• `/unsub` 或 `/unsubscribe` - 取消订阅\n"
                "• `/list` 或 `/show` - 查看当前订阅列表\n"
                "• `/stats` - 查看订阅统计\n"
                "• `/fetch` 或 `/get` - 手动获取推文\n"
                "• `/help` - 显示帮助信息\n\n"
                f"*当前聊天:* {chat_type}\n"
                f"*聊天ID:* `{chat_id}`\n"
                f"*用户:* {user.first_name or 'Unknown'}"
            )
            
            await self._safe_reply(
                update,
                welcome_message,
                parse_mode=ParseMode.MARKDOWN,
                disable_web_page_preview=True
            )
            logger.info(f"✅ /start 命令回复成功，用户: {user.id}")
        except Exception as e:
            logger.error(f"❌ 处理 /start 命令失败: {e}", exc_info=True)
            try:
                await update.message.reply_text("❌ 处理命令时发生错误，请稍后重试")
            except Exception:
                pass
    
    async def help_command(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        """处理 /help 命令"""
        try:
            # 更新最后接收消息的时间
            self._last_update_time = datetime.now()
            
            user = update.effective_user
            logger.info(f"✅ 收到 /help 命令，用户: {user.id} (@{user.username})")
            
            help_text = (
                "📖 *使用说明*\n\n"
                "*订阅用户:*\n"
                "`/subscribe elonmusk bitcoin` 或 `/sub elonmusk bitcoin`\n"
                "可以同时订阅多个用户，用空格分隔\n\n"
                "*取消订阅:*\n"
                "`/unsubscribe elonmusk` 或 `/unsub elonmusk`\n"
                "同样支持批量取消订阅\n\n"
                "*查看订阅:*\n"
                "`/list` - 显示当前群聊的所有订阅\n"
                "`/index` - 显示可搜索的订阅索引（井号标签）\n"
                "`/stats` - 显示详细统计信息\n\n"
                "*手动获取:*\n"
                "`/fetch elonmusk` 或 `/get bitcoin` - 立即获取指定用户的推文\n"
                "只能获取已订阅用户的推文\n\n"
                "*管理员命令:*\n"
                "`/admin_stats` - 全局统计（仅管理员）\n"
                "`/admin_broadcast 消息` - 全局广播（仅管理员）\n"
                "`/setinterval [秒]` - 设置/查看轮询间隔（仅管理员）\n"
                "`/setbatch 数量` - 设置批处理大小（仅管理员）\n"
                "`/dynamic` - 动态轮询设置（仅管理员）\n\n"
                "*注意事项:*\n"
                "• 用户名不需要@符号\n"
                "• 每个群聊的订阅列表是独立的\n"
                "• 订阅变化时会自动发送索引消息\n"
                "• 可以在Telegram中搜索 #用户名 快速定位"
            )
            
            await self._safe_reply(
                update,
                help_text,
                parse_mode=ParseMode.MARKDOWN
            )
            logger.info(f"✅ /help 命令回复成功，用户: {user.id}")
        except Exception as e:
            logger.error(f"❌ 处理 /help 命令失败: {e}", exc_info=True)
            try:
                await update.message.reply_text("❌ 处理命令时发生错误，请稍后重试")
            except Exception:
                pass
    
    async def sub_command(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        """处理 /sub 命令"""
        try:
            # 更新最后接收消息的时间
            self._last_update_time = datetime.now()
            
            chat_id = update.effective_chat.id
            user = update.effective_user
            
            # 添加调试日志
            logger.info(f"✅ 收到订阅命令，用户: {user.id} (@{user.username}), 群聊: {chat_id}, 参数: {context.args}")
            
            # 检查是否提供了用户名
            if not context.args:
                await self._safe_reply(
                    update,
                    "❌ 请提供要订阅的用户名\n"
                    "例如: `/sub elonmusk twitter`",
                    parse_mode=ParseMode.MARKDOWN
                )
                return
            
            
            # 添加订阅
            result = self.subscription_manager.add_subscriptions(
                str(chat_id), 
                context.args
            )
            
            # 构建回复消息
            message_parts = []
            
            if result['newly_subscribed']:
                users = ', '.join([f"@{u}" for u in result['newly_subscribed']])
                message_parts.append(f"✅ 成功订阅: {users}")
            
            if result['already_subscribed']:
                users = ', '.join([f"@{u}" for u in result['already_subscribed']])
                message_parts.append(f"ℹ️ 已经订阅: {users}")
            
            if not message_parts:
                message_parts.append("❌ 没有添加任何订阅")
            
            # 添加当前订阅数量
            current_subs = self.subscription_manager.get_subscriptions(str(chat_id))
            message_parts.append(f"\n📊 当前订阅数: {len(current_subs)}")
            
            await self._safe_reply(update, '\n'.join(message_parts))
            
            # 记录日志
            logger.info(f"✅ /sub 命令处理成功，用户 {user.id} 在群聊 {chat_id} 添加订阅: {result['newly_subscribed']}")
            
            # 动态更新 user_batch_size
            if result['newly_subscribed']:
                self.config.update_user_batch_size_from_db()
            
            # 发送订阅列表索引消息
            if result['newly_subscribed']:
                await self._send_subscription_index(update, str(chat_id))
            
            # 立即获取新订阅用户的推文（如果配置启用）
            if result['newly_subscribed'] and self.config.immediate_fetch_on_subscribe:
                await self._fetch_new_subscriptions_immediately(result['newly_subscribed'], str(chat_id))
        
        except Exception as e:
            logger.error(f"❌ 处理 /sub 命令失败: {e}", exc_info=True)
            try:
                await update.message.reply_text("❌ 处理订阅命令时发生错误，请稍后重试")
            except Exception:
                pass
    
    async def unsub_command(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        """处理 /unsub 命令"""
        # 更新最后接收消息的时间
        self._last_update_time = datetime.now()
        
        chat_id = update.effective_chat.id
        
        # 检查是否提供了用户名
        if not context.args:
            await self._safe_reply(
                update,
                "❌ 请提供要取消订阅的用户名\n"
                "例如: `/unsub elonmusk`",
                parse_mode=ParseMode.MARKDOWN
            )
            return
        
        # 移除订阅
        result = self.subscription_manager.remove_subscriptions(
            str(chat_id), 
            context.args
        )
        
        # 构建回复消息
        message_parts = []
        
        if result['removed']:
            users = ', '.join([f"@{u}" for u in result['removed']])
            message_parts.append(f"✅ 已取消订阅: {users}")
        
        if result['not_found']:
            users = ', '.join([f"@{u}" for u in result['not_found']])
            message_parts.append(f"❌ 未找到订阅: {users}")
        
        if not message_parts:
            message_parts.append("❌ 没有取消任何订阅")
        
        # 添加当前订阅数量
        current_subs = self.subscription_manager.get_subscriptions(str(chat_id))
        message_parts.append(f"\n📊 当前订阅数: {len(current_subs)}")
        
        await self._safe_reply(update, '\n'.join(message_parts))
        
        # 记录日志
        user = update.effective_user
        logger.info(f"用户 {user.id} 在群聊 {chat_id} 取消订阅: {result['removed']}")
        
        # 动态更新 user_batch_size
        if result['removed']:
            self.config.update_user_batch_size_from_db()
        
        # 发送订阅列表索引消息
        if result['removed']:
            await self._send_subscription_index(update, str(chat_id))
    
    async def list_command(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        """处理 /list 命令"""
        # 更新最后接收消息的时间
        self._last_update_time = datetime.now()
        
        chat_id = update.effective_chat.id
        subscriptions = self.subscription_manager.get_subscriptions(str(chat_id))
        
        if not subscriptions:
            await self._safe_reply(
                update,
                "📭 当前没有任何订阅\n"
                "使用 `/sub 用户名` 来添加订阅",
                parse_mode=ParseMode.MARKDOWN
            )
            return
        
        # 构建订阅列表消息
        message = f"📋 *当前订阅列表* ({len(subscriptions)} 个用户)\n\n"
        
        # 将用户名分组显示，每行最多5个
        for i in range(0, len(subscriptions), 5):
            group = subscriptions[i:i+5]
            line = ' '.join([f"@{u}" for u in group])
            message += f"{line}\n"
        
        message += f"\n💡 提示: 使用 `/index` 查看可搜索的标签索引"
        
        await self._safe_reply(
            update,
            message,
            parse_mode=ParseMode.MARKDOWN,
            disable_web_page_preview=True
        )
    
    async def index_command(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        """处理 /index 命令 - 显示订阅索引"""
        # 更新最后接收消息的时间
        self._last_update_time = datetime.now()
        
        chat_id = update.effective_chat.id
        await self._send_subscription_index(update, str(chat_id))
    
    async def stats_command(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        """处理 /stats 命令"""
        # 更新最后接收消息的时间
        self._last_update_time = datetime.now()
        
        chat_id = update.effective_chat.id
        subscriptions = self.subscription_manager.get_subscriptions(str(chat_id))
        
        message = f"📊 *群聊订阅统计*\n\n"
        message += f"• 订阅用户数: {len(subscriptions)}\n"
        message += f"• 群聊ID: `{chat_id}`\n"
        message += f"• 检查间隔: {self.config.check_interval}秒"
        
        await self._safe_reply(
            update,
            message,
            parse_mode=ParseMode.MARKDOWN
        )
    
    async def admin_stats_command(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        """处理 /admin_stats 命令（管理员专用）"""
        user_id = update.effective_user.id
        
        if not self.config.is_admin(user_id):
            await self._safe_reply(update, "❌ 此命令仅限管理员使用")
            return
        
        stats = self.subscription_manager.get_subscription_stats()
        
        message = f"🔧 *全局订阅统计*\n\n"
        message += f"• 总群聊数: {stats['total_chats']}\n"
        message += f"• 被订阅用户数: {stats['total_unique_users']}\n"
        message += f"• 总订阅数: {stats['total_subscriptions']}\n"
        message += f"• 平均每群订阅数: {stats['avg_subscriptions_per_chat']:.1f}\n"
        message += f"• Bot用户名: @{self.bot_info.username}\n"
        message += f"• 配置文件: {self.config.config_file}"
        
        await self._safe_reply(
            update,
            message,
            parse_mode=ParseMode.MARKDOWN
        )
    
    async def admin_broadcast_command(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        """处理 /admin_broadcast 命令（管理员专用）"""
        user_id = update.effective_user.id
        
        if not self.config.is_admin(user_id):
            await self._safe_reply(update, "❌ 此命令仅限管理员使用")
            return
        
        if not context.args:
            await self._safe_reply(
                update,
                "❌ 请提供要广播的消息\n"
                "例如: `/admin_broadcast 系统维护通知`",
                parse_mode=ParseMode.MARKDOWN
            )
            return
        
        broadcast_message = ' '.join(context.args)
        
        # 获取所有群聊
        all_chats = list(self.subscription_manager.subscriptions.keys())
        
        if not all_chats:
            await self._safe_reply(update, "📭 没有任何群聊可以广播")
            return
        
        # 发送广播
        success_count = 0
        for chat_id in all_chats:
            try:
                await self.telegram_sender.send_notification(
                    chat_id, 
                    f"📢 *系统通知*\n\n{broadcast_message}"
                )
                success_count += 1
                await asyncio.sleep(0.5)  # 避免频率限制
            except Exception as e:
                logger.error(f"向群聊 {chat_id} 发送广播失败: {e}")
        
        result_message = f"📢 广播完成\n"
        result_message += f"• 目标群聊: {len(all_chats)}\n"
        result_message += f"• 成功发送: {success_count}\n"
        result_message += f"• 发送失败: {len(all_chats) - success_count}"
        
        await self._safe_reply(update, result_message)
    
    async def fetch_command(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        """处理 /fetch 命令 - 手动获取指定用户的推文"""
        # 更新最后接收消息的时间
        self._last_update_time = datetime.now()
        
        chat_id = update.effective_chat.id
        user = update.effective_user
        
        # 添加调试日志
        logger.info(f"✅ 收到手动获取命令，用户: {user.id} (@{user.username}), 群聊: {chat_id}, 参数: {context.args}")
        
        if not context.args:
            await self._safe_reply(
                update,
                "❌ 请提供要获取推文的用户名\n"
                "例如: `/fetch elonmusk` 或 `/fetch elonmusk bitcoin`",
                parse_mode=ParseMode.MARKDOWN
            )
            return
        
        # 检查这些用户是否已订阅
        current_subs = self.subscription_manager.get_subscriptions(str(chat_id))
        requested_users = [username.replace('@', '').lower().strip() for username in context.args]
        
        unsubscribed_users = [u for u in requested_users if u not in current_subs]
        subscribed_users = [u for u in requested_users if u in current_subs]
        
        if unsubscribed_users:
            await self._safe_reply(
                update,
                f"⚠️ 以下用户未订阅，无法获取推文:\n"
                f"{', '.join([f'@{u}' for u in unsubscribed_users])}\n\n"
                f"请先使用 `/subscribe {' '.join(unsubscribed_users)}` 订阅这些用户",
                parse_mode=ParseMode.MARKDOWN
            )
        
        if subscribed_users:
            # 不在群里发进度，仅在控制台打日志
            logger.info(f"开始手动获取推文: {subscribed_users}")
            
            # 立即获取这些用户的推文
            await self._fetch_new_subscriptions_immediately(subscribed_users, str(chat_id))
        
        # 记录日志
        logger.info(f"用户 {user.id} 在群聊 {chat_id} 手动获取推文: {subscribed_users}")
    
    async def _send_subscription_index(self, update: Update, chat_id: str):
        """发送订阅列表索引消息，用于Telegram搜索"""
        try:
            subscriptions = self.subscription_manager.get_subscriptions(chat_id)
            
            if not subscriptions:
                logger.info(f"群聊 {chat_id} 订阅列表为空，跳过索引消息")
                return
            
            # 生成井号标签格式的索引消息
            # 每行最多10个标签，避免消息过长
            tags_per_line = 10
            index_lines = []
            
            for i in range(0, len(subscriptions), tags_per_line):
                batch = subscriptions[i:i+tags_per_line]
                line = ' '.join([f"#{username}" for username in batch])
                index_lines.append(line)
            
            # 构建完整的索引消息（不使用Markdown，避免特殊字符解析错误）
            index_message = "📑 当前订阅索引 (共 {} 个用户)\n\n{}".format(
                len(subscriptions),
                '\n'.join(index_lines)
            )
            
            # 发送索引消息（纯文本，不使用Markdown）
            await self._safe_reply(
                update,
                index_message,
                parse_mode=None  # 不使用任何格式解析
            )
            
            logger.info(f"✅ 已发送订阅索引消息到群聊 {chat_id}，包含 {len(subscriptions)} 个用户")
            
        except Exception as e:
            logger.error(f"❌ 发送订阅索引消息失败: {e}", exc_info=True)
    
    async def handle_message(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        """处理普通消息（用于调试）"""
        user = update.effective_user
        chat_id = update.effective_chat.id
        message_text = update.message.text
        
        # 更新最后接收消息的时间
        self._last_update_time = datetime.now()
        
        logger.info(f"收到普通消息，用户: {user.id}, 群聊: {chat_id}, 内容: {message_text}")
        
        # 发送提示消息
        await self._safe_reply(
            update,
            "👋 你好！我是Twitter订阅机器人\n"
            "请使用命令与我交互：\n"
            "• /start - 开始使用\n"
            "• /help - 查看帮助\n"
            "• /subscribe 用户名 - 订阅Twitter用户\n"
            "• /fetch 用户名 - 立即获取推文\n"
            "• /list - 查看订阅列表"
        )
    
    async def _health_check_loop(self):
        """健康检查循环，定期检查连接状态"""
        check_interval = 180  # 3分钟检查一次（提高检查频率）
        
        while True:
            try:
                if self._stop_event and self._stop_event.is_set():
                    logger.info("健康检查循环停止")
                    break
                
                await asyncio.sleep(check_interval)
                
                # 检查是否长时间没有收到更新（放宽检测，避免误报）
                if self._last_update_time:
                    time_since_update = (datetime.now() - self._last_update_time).total_seconds()
                    if time_since_update > 7200:  # 超过2小时才重启（避免过于敏感）
                        logger.warning(f"⚠️ 长时间未收到Telegram更新 ({time_since_update/60:.1f}分钟)，准备重启轮询以自愈")
                        # 触发自愈重启
                        self.request_restart()
                
                # 尝试调用getMe确认连接正常
                if self.application and self.application.bot:
                    try:
                        me = await self.application.bot.get_me()
                        logger.info(f"✅ 健康检查通过，Bot: @{me.username}")
                    except Exception as e:
                        logger.error(f"❌ 健康检查失败: {e}")
                        # 健康检查失败也请求重启
                        self.request_restart()
                
            except asyncio.CancelledError:
                logger.info("健康检查任务被取消")
                break
            except Exception as e:
                logger.error(f"健康检查出错: {e}")
    
    async def broadcast_tweet(self, tweet_data: Dict, username: str) -> bool:
        """向订阅了该用户的所有群聊广播推文
        
        Returns:
            bool: 是否成功发送到所有群聊
        """
        # 获取订阅了该用户的群聊
        chat_ids = self.subscription_manager.get_chats_for_user(username)
        
        if not chat_ids:
            logger.debug(f"没有群聊订阅 @{username}")
            return True  # 没有订阅者也算成功
        
        # 转换推文格式（异步版本，避免事件循环冲突）
        try:
            results = await self.twitter_converter.convert_async(tweet_data)
        except Exception as e:
            logger.error(f"转换 @{username} 的推文失败: {e}")
            return False
        
        if not results:
            logger.warning(f"无法转换 @{username} 的推文")
            return False
        
        # 向每个群聊发送推文
        success_count = 0
        for chat_id in chat_ids:
            try:
                all_sent = True
                for result in results:
                    sent = await self.telegram_sender.send_tweet(chat_id, result)
                    if not sent:
                        all_sent = False
                        break
                
                if all_sent:
                    success_count += 1
                    
            except Exception as e:
                logger.error(f"向群聊 {chat_id} 发送推文失败: {e}")
        
        total_success = success_count == len(chat_ids)
        logger.info(f"@{username} 的推文已发送到 {success_count}/{len(chat_ids)} 个群聊")
        
        return total_success
    
    async def _fetch_new_subscriptions_immediately(self, usernames: List[str], chat_id: str):
        """立即获取新订阅用户的推文"""
        logger.info(f"开始为群聊 {chat_id} 立即获取新订阅用户的推文: {usernames}")
        
        try:
            # 不在群里发进度，仅在控制台打日志
            logger.info(f"立即获取批次: {usernames}")
            
            # 获取Twitter fetcher实例（通过BotManager或其他方式）
            twitter_fetcher = getattr(self, '_twitter_fetcher', None)
            if not twitter_fetcher:
                logger.warning("Twitter fetcher 不可用，无法立即获取推文")
                await self.telegram_sender.send_notification(
                    chat_id,
                    "⚠️ 推文获取器暂时不可用，将在下次定时检查时获取推文"
                )
                return
            
            total_new_tweets = 0
            
            # 分批处理：立即处理前几个，剩余的安排延迟处理
            batch_size = self.config.user_batch_size
            immediate_batch = usernames[:batch_size]  # 立即处理配置数量的用户
            remaining_users = usernames[batch_size:]  # 剩余用户
            
            # 处理立即批次
            for username in immediate_batch:
                try:
                    logger.info(f"立即获取 @{username} 的推文")
                    
                    # 根据缓存决定是否全量抓取
                    user_state = twitter_fetcher.cache.get_user_state(username)
                    is_new_user = user_state.last_timestamp == 0

                    tweets = await twitter_fetcher.fetch_user_tweets(
                        username,
                        get_all_for_new_user=is_new_user
                    )
                    
                    if tweets:
                        total_new_tweets += len(tweets)
                        logger.info(f"@{username} 获取到 {len(tweets)} 条新推文")
                        
                        # 逐条发送推文
                        for tweet in tweets:
                            await self.broadcast_tweet(tweet, username)
                    else:
                        logger.info(f"@{username} 暂无新推文")
                        
                except Exception as e:
                    logger.error(f"获取 @{username} 的推文失败: {e}")
                    await self.telegram_sender.send_notification(
                        chat_id,
                        f"❌ 获取 @{username} 的推文失败: {str(e)}"
                    )
            
            # 安排剩余用户的延迟处理（静默，不在群里提示）
            if remaining_users:
                await self._schedule_remaining_users(chat_id, remaining_users)
            
            # 完成后不在群里发送统计，仅记录日志
            logger.info(f"立即获取完成，总推送 {total_new_tweets} 条（群聊 {chat_id}）")
                
            # 保存缓存
            if hasattr(twitter_fetcher, 'cache'):
                twitter_fetcher.cache.save_cache()
                
        except Exception as e:
            logger.error(f"立即获取推文过程中发生错误: {e}")
            logger.error(f"获取推文时发生错误（群聊 {chat_id}）: {str(e)}")
    
    async def _schedule_remaining_users(self, chat_id: str, remaining_users: List[str]):
        """安排剩余用户的延迟处理"""
        if not hasattr(self, 'pending_users'):
            self.pending_users = {}
        
        # 将剩余用户按配置数量一批分组
        batch_size = self.config.user_batch_size
        batches = [remaining_users[i:i+batch_size] for i in range(0, len(remaining_users), batch_size)]
        
        # 存储待处理用户
        if chat_id not in self.pending_users:
            self.pending_users[chat_id] = []
        
        for batch in batches:
            self.pending_users[chat_id].extend(batch)
        
        # 不在群里发送调度提示，仅记录日志
        logger.info(
            f"已安排 {len(remaining_users)} 个用户进行延迟处理；批次数 {len(batches)}；群聊 {chat_id}"
        )

    async def setinterval_command(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        """/setinterval <秒> - 设置轮询间隔（管理员）"""
        user_id = update.effective_user.id
        if not self.config.is_admin(user_id):
            await self._safe_reply(update, "❌ 此命令仅限管理员使用")
            return
        if not context.args:
            # 显示当前配置信息
            dynamic_config = self.config.config.get('dynamic_polling', {})
            if dynamic_config.get('enabled', False):
                base_interval = dynamic_config.get('base_interval', self.config.check_interval)
                variation_percent = dynamic_config.get('variation_percent', 30)
                min_interval = dynamic_config.get('min_interval', base_interval // 2)
                max_interval = dynamic_config.get('max_interval', base_interval * 2)
                
                response = (
                    "📊 *当前轮询配置*\n\n"
                    "🔄 *动态轮询模式*：已启用\n"
                    f"⏱️ *基础间隔*：{base_interval}秒 ({base_interval//60}分钟)\n"
                    f"📈 *浮动范围*：±{variation_percent}%\n"
                    f"⬇️ *最小间隔*：{min_interval}秒 ({min_interval//60}分钟)\n"
                    f"⬆️ *最大间隔*：{max_interval}秒 ({max_interval//60}分钟)\n\n"
                    "💡 *用法*：`/setinterval <秒>`\n"
                    "例如：`/setinterval 1800` （30分钟）"
                )
            else:
                current_interval = self.config.check_interval
                response = (
                    "📊 *当前轮询配置*\n\n"
                    "⏹️ *固定轮询模式*\n"
                    f"⏱️ *间隔*：{current_interval}秒 ({current_interval//60}分钟)\n\n"
                    "💡 *用法*：`/setinterval <秒>`\n"
                    "例如：`/setinterval 1800` （30分钟）"
                )
            
            await self._safe_reply(update, response, parse_mode=ParseMode.MARKDOWN)
            return
            
        try:
            seconds = int(context.args[0])
            seconds = max(30, seconds)
        except ValueError:
            await self._safe_reply(update, "❌ 无效的秒数，请输入大于30的整数")
            return
        
        # 通过BotManager注入的scheduler引用更新间隔
        scheduler = getattr(self, '_scheduler', None)
        if scheduler is None:
            await self._safe_reply(update, "⚠️ 调度器不可用")
            return
        
        # 检查是否启用了动态轮询
        dynamic_config = self.config.config.get('dynamic_polling', {})
        
        scheduler.set_batch_interval(seconds)
        
        if dynamic_config.get('enabled', False):
            # 动态轮询模式
            base_interval = dynamic_config.get('base_interval', seconds)
            variation_percent = dynamic_config.get('variation_percent', 30)
            min_interval = dynamic_config.get('min_interval', base_interval // 2)
            max_interval = dynamic_config.get('max_interval', base_interval * 2)
            
            response = (
                f"✅ *轮询间隔已更新*\n\n"
                f"🔄 *模式*：动态轮询\n"
                f"⏱️ *基础间隔*：{seconds}秒 ({seconds//60}分钟)\n"
                f"📈 *浮动范围*：±{variation_percent}%\n"
                f"📊 *实际范围*：{min_interval//60}-{max_interval//60}分钟\n\n"
                f"💡 下次轮询将在新的间隔范围内随机确定"
            )
        else:
            # 固定轮询模式
            response = (
                f"✅ *轮询间隔已更新*\n\n"
                f"⏹️ *模式*：固定轮询\n"
                f"⏱️ *间隔*：{seconds}秒 ({seconds//60}分钟)\n\n"
                f"💡 将于下次轮询时生效"
            )
        
        await self._safe_reply(update, response, parse_mode=ParseMode.MARKDOWN)
    
    async def setbatch_command(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        """/setbatch <数量> - 设置每次检查的用户数量（管理员）"""
        user_id = update.effective_user.id
        if not self.config.is_admin(user_id):
            await self._safe_reply(update, "❌ 此命令仅限管理员使用")
            return
        
        if not context.args:
            current_batch_size = self.config.user_batch_size
            await self._safe_reply(
                update,
                f"📊 *当前批处理设置*\n\n"
                f"• 每次检查用户数: {current_batch_size}\n"
                f"• 检查间隔: {self.config.check_interval}秒\n\n"
                f"*用法:* `/setbatch <数量>`\n"
                f"*范围:* 1-50 个用户",
                parse_mode="Markdown"
            )
            return
        
        try:
            batch_size = int(context.args[0])
            if batch_size < 1 or batch_size > 50:
                await self._safe_reply(
                    update,
                    "❌ 批处理大小必须在 1-50 之间"
                )
                return
        except ValueError:
            await self._safe_reply(update, "❌ 请输入有效的数字")
            return
        
        # 更新配置
        self.config.set('user_batch_size', batch_size)
        self.config.save_config()
        
        await self._safe_reply(
            update,
            f"✅ *批处理大小已更新*\n\n"
            f"• 每次检查用户数: {batch_size}\n"
            f"• 设置将在下次检查时生效\n"
            f"• 配置已保存到文件",
            parse_mode="Markdown"
        )
    
    async def dynamic_command(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        """/dynamic - 动态轮询设置（管理员）"""
        user_id = update.effective_user.id
        if not self.config.is_admin(user_id):
            await self._safe_reply(update, "❌ 此命令仅限管理员使用")
            return
        
        dynamic_config = self.config.config.get('dynamic_polling', {})
        
        if not context.args:
            # 显示当前动态轮询配置
            if dynamic_config.get('enabled', False):
                base_interval = dynamic_config.get('base_interval', self.config.check_interval)
                variation_percent = dynamic_config.get('variation_percent', 30)
                min_interval = dynamic_config.get('min_interval', base_interval // 2)
                max_interval = dynamic_config.get('max_interval', base_interval * 2)
                
                response = (
                    "🔄 *动态轮询配置*\n\n"
                    f"✅ *状态*：已启用\n"
                    f"⏱️ *基础间隔*：{base_interval}秒 ({base_interval//60}分钟)\n"
                    f"📈 *浮动范围*：±{variation_percent}%\n"
                    f"⬇️ *最小间隔*：{min_interval}秒 ({min_interval//60}分钟)\n"
                    f"⬆️ *最大间隔*：{max_interval}秒 ({max_interval//60}分钟)\n\n"
                    "*可用命令：*\n"
                    "`/dynamic enable` - 启用动态轮询\n"
                    "`/dynamic disable` - 禁用动态轮询\n"
                    "`/dynamic variation <百分比>` - 设置浮动百分比\n"
                    "`/dynamic limits <最小秒> <最大秒>` - 设置间隔限制"
                )
            else:
                response = (
                    "🔄 *动态轮询配置*\n\n"
                    f"❌ *状态*：已禁用\n"
                    f"⏱️ *当前间隔*：{self.config.check_interval}秒 ({self.config.check_interval//60}分钟)\n\n"
                    "*可用命令：*\n"
                    "`/dynamic enable` - 启用动态轮询\n"
                    "`/dynamic disable` - 禁用动态轮询\n"
                    "`/dynamic variation <百分比>` - 设置浮动百分比\n"
                    "`/dynamic limits <最小秒> <最大秒>` - 设置间隔限制"
                )
            
            await self._safe_reply(update, response, parse_mode=ParseMode.MARKDOWN)
            return
        
        command = context.args[0].lower()
        
        if command == "enable":
            # 启用动态轮询
            if not dynamic_config:
                dynamic_config = {
                    'enabled': True,
                    'base_interval': self.config.check_interval,
                    'variation_percent': 30,
                    'min_interval': self.config.check_interval // 2,
                    'max_interval': self.config.check_interval * 2
                }
            else:
                dynamic_config['enabled'] = True
            
            self.config.config['dynamic_polling'] = dynamic_config
            self.config.save_config()
            
            await self._safe_reply(
                update,
                f"✅ *动态轮询已启用*\n\n"
                f"⏱️ 基础间隔: {dynamic_config['base_interval']}秒\n"
                f"📈 浮动范围: ±{dynamic_config['variation_percent']}%\n"
                f"📊 实际范围: {dynamic_config['min_interval']//60}-{dynamic_config['max_interval']//60}分钟",
                parse_mode=ParseMode.MARKDOWN
            )
            
        elif command == "disable":
            # 禁用动态轮询
            dynamic_config['enabled'] = False
            self.config.config['dynamic_polling'] = dynamic_config
            self.config.save_config()
            
            await self._safe_reply(
                update,
                f"❌ *动态轮询已禁用*\n\n"
                f"⏹️ 将使用固定间隔: {self.config.check_interval}秒 ({self.config.check_interval//60}分钟)",
                parse_mode=ParseMode.MARKDOWN
            )
            
        elif command == "variation":
            # 设置浮动百分比
            if len(context.args) < 2:
                await self._safe_reply(update, "❌ 用法: `/dynamic variation <百分比>`\n例如: `/dynamic variation 25`", parse_mode=ParseMode.MARKDOWN)
                return
            
            try:
                percent = int(context.args[1])
                if not 5 <= percent <= 80:
                    await self._safe_reply(update, "❌ 浮动百分比必须在5-80%之间")
                    return
                
                if not dynamic_config:
                    dynamic_config = {
                        'enabled': False,
                        'base_interval': self.config.check_interval,
                        'variation_percent': percent,
                        'min_interval': self.config.check_interval // 2,
                        'max_interval': self.config.check_interval * 2
                    }
                else:
                    dynamic_config['variation_percent'] = percent
                
                self.config.config['dynamic_polling'] = dynamic_config
                self.config.save_config()
                
                await self._safe_reply(
                    update,
                    f"✅ *浮动百分比已更新*\n\n"
                    f"📈 新的浮动范围: ±{percent}%",
                    parse_mode=ParseMode.MARKDOWN
                )
                
            except ValueError:
                await self._safe_reply(update, "❌ 请输入有效的百分比数字")
                
        elif command == "limits":
            # 设置间隔限制
            if len(context.args) < 3:
                await self._safe_reply(update, "❌ 用法: `/dynamic limits <最小秒> <最大秒>`\n例如: `/dynamic limits 900 7200`", parse_mode=ParseMode.MARKDOWN)
                return
            
            try:
                min_interval = int(context.args[1])
                max_interval = int(context.args[2])
                
                if min_interval < 30:
                    await self._safe_reply(update, "❌ 最小间隔不能少于30秒")
                    return
                if max_interval < min_interval:
                    await self._safe_reply(update, "❌ 最大间隔不能小于最小间隔")
                    return
                if max_interval > 86400:  # 24小时
                    await self._safe_reply(update, "❌ 最大间隔不能超过24小时(86400秒)")
                    return
                
                if not dynamic_config:
                    dynamic_config = {
                        'enabled': False,
                        'base_interval': self.config.check_interval,
                        'variation_percent': 30,
                        'min_interval': min_interval,
                        'max_interval': max_interval
                    }
                else:
                    dynamic_config['min_interval'] = min_interval
                    dynamic_config['max_interval'] = max_interval
                
                self.config.config['dynamic_polling'] = dynamic_config
                self.config.save_config()
                
                await self._safe_reply(
                    update,
                    f"✅ *间隔限制已更新*\n\n"
                    f"⬇️ 最小间隔: {min_interval}秒 ({min_interval//60}分钟)\n"
                    f"⬆️ 最大间隔: {max_interval}秒 ({max_interval//60}分钟)",
                    parse_mode=ParseMode.MARKDOWN
                )
                
            except ValueError:
                await self._safe_reply(update, "❌ 请输入有效的秒数")
                
        else:
            await self._safe_reply(
                update,
                "❌ 未知的动态轮询命令\n\n"
                "*可用命令：*\n"
                "`/dynamic enable` - 启用动态轮询\n"
                "`/dynamic disable` - 禁用动态轮询\n"
                "`/dynamic variation <百分比>` - 设置浮动百分比\n"
                "`/dynamic limits <最小秒> <最大秒>` - 设置间隔限制",
                parse_mode=ParseMode.MARKDOWN
            )
    
    def _create_application(self):
        """创建 Application 实例"""
        try:
            builder = Application.builder().token(self.config.bot_token)

            # 从配置构造更稳健的 HTTPXRequest，分别用于发送和获取更新
            telegram_config = getattr(self.config, 'telegram_config', {}) if hasattr(self.config, 'telegram_config') else {}
            proxy_url = None
            if hasattr(self.config, 'get_proxy_url'):
                proxy_url = self.config.get_proxy_url()

            request_kwargs = {
                'pool_timeout': telegram_config.get('pool_timeout', 120),
                'read_timeout': telegram_config.get('read_timeout', 60),
                'write_timeout': telegram_config.get('write_timeout', 60),
                'connect_timeout': telegram_config.get('connect_timeout', 30),
                'connection_pool_size': telegram_config.get('pool_size', 20),
            }
            if proxy_url:
                request_kwargs['proxy'] = proxy_url
                logger.info(f"轮询和发送将通过代理: {proxy_url}")

            # 为发送和获取更新各自配置独立连接池，避免互相影响
            send_request = HTTPXRequest(**request_kwargs)
            updates_request = HTTPXRequest(**{**request_kwargs, 'connection_pool_size': max(4, int(request_kwargs.get('connection_pool_size', 20) / 2))})

            builder.request(send_request)
            builder.get_updates_request(updates_request)
            
            # 选择 Telegram API 端点（自建API或官方API）
            base_url = self._select_bot_api_endpoint(request_kwargs)
            if base_url:
                builder.base_url(base_url)

            self.application = builder.build()
        except Exception as e:
            logger.error(f"创建 Application 失败: {e}")
            raise

    def _select_bot_api_endpoint(self, request_kwargs: dict) -> Optional[str]:
        """选择 Bot API 端点，优先使用自建API，失败则回退到官方API"""
        telegram_api_config = getattr(self.config, 'telegram_api_config', {})
        custom_base_url = telegram_api_config.get('custom_base_url')
        official_base_url = telegram_api_config.get('official_base_url', 'https://api.telegram.org/bot')
        enable_fallback = telegram_api_config.get('enable_fallback', True)
        
        # 如果未配置自建API，使用官方API（返回None表示使用默认）
        if not custom_base_url:
            logger.info("使用官方Telegram API")
            return None
        
        # 如果未启用回退，直接使用自建API
        if not enable_fallback:
            logger.info(f"使用自建Telegram API（无回退）: {custom_base_url}")
            return custom_base_url
        
        # 尝试检查自建API健康状态
        if self._check_bot_api_health(custom_base_url, request_kwargs):
            logger.info(f"✅ 自建Telegram API可用: {custom_base_url}")
            return custom_base_url
        else:
            logger.warning(f"⚠️ 自建Telegram API不可用，回退到官方API")
            return None  # 返回None使用默认官方API
    
    def _check_bot_api_health(self, base_url: str, request_kwargs: dict) -> bool:
        """检查 Bot API 健康状态"""
        import httpx
        
        # 构造健康检查URL（使用虚拟token测试连接）
        test_url = f"{base_url}TEST_TOKEN/getMe"
        
        try:
            telegram_api_config = getattr(self.config, 'telegram_api_config', {})
            timeout = telegram_api_config.get('health_check_timeout', 5)
            proxy = request_kwargs.get('proxy')
            
            # 使用 httpx 直接检查
            with httpx.Client(proxy=proxy, timeout=timeout) as client:
                response = client.post(test_url)
                # 即使返回401/404，只要能连接就说明API可用
                return response.status_code in [200, 401, 404]
        except Exception as e:
            logger.debug(f"自建Bot API健康检查失败: {e}")
            return False
    
    async def _cleanup_application(self):
        """停止并关闭 Application，忽略重复调用或状态异常"""
        if not self.application:
            return

        # 停止Updater
        if self.application.updater and self.application.updater.running:
            try:
                await self.application.updater.stop()
            except Exception as e:
                logger.warning(f"停止Updater时出错: {e}")

        # 停止Application
        if self.application.running:
            try:
                await self.application.stop()
            except Exception as e:
                logger.warning(f"停止Application时出错: {e}")

        # 关闭资源
        try:
            await self.application.shutdown()
        except Exception as e:
            logger.warning(f"关闭Application时出错: {e}")

    def set_twitter_fetcher(self, twitter_fetcher):
        """设置Twitter fetcher实例（由BotManager调用）"""
        self._twitter_fetcher = twitter_fetcher
    
    def setup_handlers(self):
        """设置命令处理器"""
        if not self.application:
            self._create_application()
        
        # 添加命令处理器
        self.application.add_handler(CommandHandler("start", self.start_command))
        self.application.add_handler(CommandHandler("help", self.help_command))
        
        # 订阅命令（支持多个别名）
        self.application.add_handler(CommandHandler("sub", self.sub_command))
        self.application.add_handler(CommandHandler("subscribe", self.sub_command))
        self.application.add_handler(CommandHandler("add", self.sub_command))
        
        # 取消订阅命令（支持多个别名）
        self.application.add_handler(CommandHandler("unsub", self.unsub_command))
        self.application.add_handler(CommandHandler("unsubscribe", self.unsub_command))
        self.application.add_handler(CommandHandler("remove", self.unsub_command))
        self.application.add_handler(CommandHandler("rm", self.unsub_command))
        
        # 查看命令
        self.application.add_handler(CommandHandler("list", self.list_command))
        self.application.add_handler(CommandHandler("ls", self.list_command))
        self.application.add_handler(CommandHandler("show", self.list_command))
        
        # 索引命令
        self.application.add_handler(CommandHandler("index", self.index_command))
        
        # 统计命令
        self.application.add_handler(CommandHandler("stats", self.stats_command))
        
        # 手动获取命令
        self.application.add_handler(CommandHandler("fetch", self.fetch_command))
        self.application.add_handler(CommandHandler("get", self.fetch_command))
        self.application.add_handler(CommandHandler("update", self.fetch_command))
        
        # 管理员命令
        self.application.add_handler(CommandHandler("admin_stats", self.admin_stats_command))
        self.application.add_handler(CommandHandler("admin_broadcast", self.admin_broadcast_command))
        self.application.add_handler(CommandHandler("setinterval", self.setinterval_command))
        self.application.add_handler(CommandHandler("setbatch", self.setbatch_command))
        self.application.add_handler(CommandHandler("dynamic", self.dynamic_command))
        
        # 添加消息处理器用于调试
        from telegram.ext import MessageHandler
        self.application.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, self.handle_message))
        
        logger.info("命令处理器已设置")
    
    async def run_polling(self):
        """运行Bot轮询，使用 python-telegram-bot v20/21 API，增强自愈性"""
        if not self.application:
            self.setup_handlers()

        max_retries = float('inf')  # 无限重试，保持服务可用
        retry_count = 0
        base_delay = 5  # 基础延迟秒数
        consecutive_errors = 0  # 连续错误计数

        while True:
            # 如果外部请求了完全停止（而非重启），跳出主循环
            if self._stop_event and self._stop_event.is_set() and not self._restart_requested:
                logger.info("检测到停止请求，终止轮询重试流程")
                break

            # 每次循环重置 stop 事件
            current_stop_event = asyncio.Event()
            self._stop_event = current_stop_event
            self._restart_requested = False
            try:
                retry_count += 1
                logger.info(f"机器人开始轮询... (尝试 {retry_count})")

                # 启动 Application（不要重复初始化，因为已经在initialize()方法中初始化过了）
                await self.application.start()

                # 确保未设置残留 webhook，避免与长轮询冲突
                try:
                    await self.application.bot.delete_webhook(drop_pending_updates=True)
                except Exception:
                    pass

                # 对于 v20/21，优先使用内置 Updater；若不可用则报错并走重试逻辑
                if not getattr(self.application, 'updater', None):
                    raise RuntimeError("当前 Application 未启用 Updater，无法启动轮询")

                # 配置轮询参数，增加连接稳定性
                await self.application.updater.start_polling(
                    allowed_updates=Update.ALL_TYPES,
                    drop_pending_updates=True,
                    # 增加轮询超时和重试间隔，避免频繁重连
                    poll_interval=2.0,  # 轮询间隔2秒（减少请求频率）
                    timeout=60,  # 长轮询超时60秒（增加稳定性）
                )

                logger.info("✅ Bot轮询已成功启动")
                consecutive_errors = 0  # 重置连续错误计数
                
                # 启动健康检查任务
                if not self._health_check_task or self._health_check_task.done():
                    self._health_check_task = asyncio.create_task(self._health_check_loop())
                    logger.info("健康检查任务已启动")

                # 等待停止事件（由 stop() 或自愈重启 触发）
                await current_stop_event.wait()

                # 根据是停止还是重启，决定是否继续主循环
                if self._restart_requested:
                    logger.info("检测到自愈重启请求，准备重启轮询...")
                    # 清理后继续 while 循环
                else:
                    logger.info("Bot轮询正常停止")
                    break

            except Exception as e:
                consecutive_errors += 1
                error_type = type(e).__name__
                
                logger.warning(f"⚠️ 轮询连接失败 [{error_type}]: {e}")

                # 计算延迟时间（指数退避，但有上下限）
                if consecutive_errors <= 3:
                    delay = base_delay  # 前3次错误快速重试
                else:
                    delay = min(base_delay * (2 ** (consecutive_errors - 3)), 120)  # 最大2分钟
                logger.info(f"将在 {delay} 秒后重试... (连续错误: {consecutive_errors})")

                await asyncio.sleep(delay)

            finally:
                # 无论正常停止、失败或请求重启，都进行清理、重建
                try:
                    await self._cleanup_application()
                except Exception as ce:
                    logger.warning(f"清理 Application 时出错: {ce}")
                
                # 重新创建application和handlers
                try:
                    self.application = None
                    self._create_application()
                    await self.application.initialize()
                    self.setup_handlers()
                except Exception as init_error:
                    logger.error(f"重新初始化Application失败: {init_error}")

        # 最终清理
        await self._cleanup_application()
        self._stop_event = None

    async def stop(self):
        """停止机器人，使用 python-telegram-bot v20/21 API"""
        logger.info("正在停止Telegram机器人...")
        
        # 停止健康检查任务
        if self._health_check_task and not self._health_check_task.done():
            self._health_check_task.cancel()
            try:
                await self._health_check_task
            except asyncio.CancelledError:
                pass
        
        if not self._stop_event:
            self._stop_event = asyncio.Event()
        if self.application:
            await self._cleanup_application()
        if self._stop_event and not self._stop_event.is_set():
            self._stop_event.set()
        if self.telegram_sender and hasattr(self.telegram_sender, 'session') and self.telegram_sender.session:
            await self.telegram_sender.session.close()
        logger.info("Telegram机器人已停止")

    def request_restart(self):
        """请求自愈重启：由健康检查调用，促使轮询任务重启"""
        # 仅设置标志并触发停止事件，由主循环决定是否重启
        self._restart_requested = True
        if self._stop_event and not self._stop_event.is_set():
            self._stop_event.set()


# 错误处理装饰器
def handle_telegram_errors(func):
    """装饰器：处理Telegram错误"""
    async def wrapper(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        try:
            return await func(self, update, context)
        except TelegramError as e:
            logger.error(f"Telegram错误: {e}")
            try:
                await self._safe_reply(update, "❌ 处理命令时发生错误，请稍后重试", parse_mode=ParseMode.MARKDOWN)
            except Exception:
                pass
        except Exception as e:
            logger.error(f"未知错误: {e}")
            try:
                await self._safe_reply(update, "❌ 系统错误，请联系管理员", parse_mode=ParseMode.MARKDOWN)
            except Exception:
                pass
    return wrapper
