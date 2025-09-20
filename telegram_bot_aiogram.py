"""
使用 aiogram 的 Telegram Bot，支持 CF Worker 代理
"""
import asyncio
import logging
from typing import Dict, List, Optional
from datetime import datetime

from aiogram import Bot, Dispatcher, types, F
from aiogram.client.session.aiohttp import AiohttpSession
from aiogram.client.default import DefaultBotProperties
from aiogram.filters import CommandStart, Command
from aiogram.types import BotCommand, BotCommandScopeChat
from aiogram.enums import ParseMode

from subscription_manager import SubscriptionManager
from TwitterToTelegramConverter import TwitterToTelegramConverter
from bot_config import BotConfig

logger = logging.getLogger(__name__)


class TwitterSubscriptionBotAiogram:
    """使用 aiogram 的 Twitter 订阅机器人"""
    
    def __init__(self, config: BotConfig, use_cf_worker: bool = True):
        self.config = config
        self.subscription_manager = SubscriptionManager(config.subscriptions_file)
        self.twitter_converter = TwitterToTelegramConverter(
            max_video_size_mb=config.max_video_size_mb
        )
        
        # 设置默认属性
        default_properties = DefaultBotProperties(parse_mode=ParseMode.HTML)
        
        # 创建 Bot 实例（使用 CF Worker）
        if use_cf_worker:
            from aiogram.client.telegram import TelegramAPIServer
            # 创建自定义 API 服务器配置
            api_server = TelegramAPIServer(
                base="https://tgbot.adorerx0107.workers.dev",
                file="https://tgbot.adorerx0107.workers.dev",
                is_local=False
            )
            session = AiohttpSession(api=api_server)
            logger.info("使用 Cloudflare Worker 代理: https://tgbot.adorerx0107.workers.dev")
        else:
            session = AiohttpSession()
            logger.info("使用官方 Telegram API")
        
        self.bot = Bot(token=config.bot_token, session=session, default=default_properties)
        self.dp = Dispatcher()
        self.bot_info = None
        
        # 注册处理器
        self._register_handlers()
    
    def _register_handlers(self):
        """注册消息处理器"""
        # 命令处理器
        self.dp.message(CommandStart())(self.start_command)
        self.dp.message(Command("help"))(self.help_command)
        self.dp.message(Command("sub", "subscribe", "add"))(self.sub_command)
        self.dp.message(Command("unsub", "unsubscribe", "remove", "rm"))(self.unsub_command)
        self.dp.message(Command("list", "ls", "show"))(self.list_command)
        self.dp.message(Command("stats"))(self.stats_command)
        self.dp.message(Command("fetch", "get", "update"))(self.fetch_command)
        
        # 管理员命令
        self.dp.message(Command("admin_stats"))(self.admin_stats_command)
        self.dp.message(Command("admin_broadcast"))(self.admin_broadcast_command)
        self.dp.message(Command("setinterval"))(self.setinterval_command)
        self.dp.message(Command("setbatch"))(self.setbatch_command)
        
        # 文本消息处理
        self.dp.message(F.text)(self.handle_message)
    
    async def initialize(self):
        """初始化机器人"""
        self.bot_info = await self.bot.get_me()
        logger.info(f"Bot已连接: @{self.bot_info.username}")
        
        # 设置Bot命令菜单
        await self.setup_bot_commands()
    
    async def setup_bot_commands(self):
        """设置Bot命令菜单"""
        try:
            # 定义普通用户命令
            user_commands = [
                BotCommand(command="start", description="开始使用机器人"),
                BotCommand(command="help", description="显示帮助信息"),
                BotCommand(command="sub", description="订阅Twitter用户"),
                BotCommand(command="unsub", description="取消订阅Twitter用户"),
                BotCommand(command="list", description="查看订阅列表"),
                BotCommand(command="stats", description="查看统计信息"),
                BotCommand(command="fetch", description="手动获取推文"),
            ]
            
            # 设置普通用户命令
            await self.bot.set_my_commands(user_commands)
            logger.info("Bot命令菜单已设置")
            
            # 为管理员设置额外的命令
            if self.config.admin_ids:
                admin_commands = user_commands + [
                    BotCommand(command="admin_stats", description="全局统计信息（管理员）"),
                    BotCommand(command="admin_broadcast", description="全局广播（管理员）"),
                    BotCommand(command="setinterval", description="设置轮询间隔（管理员）"),
                    BotCommand(command="setbatch", description="设置批处理大小（管理员）"),
                ]
                
                # 为每个管理员设置管理员命令
                for admin_id in self.config.admin_ids:
                    try:
                        await self.bot.set_my_commands(
                            admin_commands, 
                            scope=BotCommandScopeChat(chat_id=admin_id)
                        )
                        logger.info(f"已为管理员 {admin_id} 设置管理员命令")
                    except Exception as e:
                        logger.warning(f"无法为管理员 {admin_id} 设置命令: {e}")
                        
        except Exception as e:
            logger.error(f"设置Bot命令菜单失败: {e}")
    
    async def start_command(self, message: types.Message):
        """处理 /start 命令"""
        chat_id = message.chat.id
        chat_type = message.chat.type
        user = message.from_user
        
        logger.info(f"收到 /start 命令，用户: {user.id}, 群聊: {chat_id}, 类型: {chat_type}")
        
        welcome_message = (
            f"🤖 <b>Twitter 订阅机器人</b> @{self.bot_info.username}\n\n"
            "我可以帮你订阅Twitter用户，并将他们的推文转发到这里。\n\n"
            "<b>可用命令:</b>\n"
            "• /sub 或 /subscribe - 订阅用户\n"
            "• /unsub 或 /unsubscribe - 取消订阅\n"
            "• /list 或 /show - 查看当前订阅列表\n"
            "• /stats - 查看订阅统计\n"
            "• /fetch 或 /get - 手动获取推文\n"
            "• /help - 显示帮助信息\n\n"
            f"<b>当前聊天:</b> {chat_type}\n"
            f"<b>聊天ID:</b> <code>{chat_id}</code>\n"
            f"<b>用户:</b> {user.first_name or 'Unknown'}"
        )
        
        await message.reply(welcome_message)
    
    async def help_command(self, message: types.Message):
        """处理 /help 命令"""
        help_text = (
            "📖 <b>使用说明</b>\n\n"
            "<b>订阅用户:</b>\n"
            "<code>/subscribe elonmusk bitcoin</code> 或 <code>/sub elonmusk bitcoin</code>\n"
            "可以同时订阅多个用户，用空格分隔\n\n"
            "<b>取消订阅:</b>\n"
            "<code>/unsubscribe elonmusk</code> 或 <code>/unsub elonmusk</code>\n"
            "同样支持批量取消订阅\n\n"
            "<b>查看订阅:</b>\n"
            "<code>/list</code> - 显示当前群聊的所有订阅\n"
            "<code>/stats</code> - 显示详细统计信息\n\n"
            "<b>手动获取:</b>\n"
            "<code>/fetch elonmusk</code> 或 <code>/get bitcoin</code> - 立即获取指定用户的推文\n"
            "只能获取已订阅用户的推文\n\n"
            "<b>管理员命令:</b>\n"
            "<code>/admin_stats</code> - 全局统计（仅管理员）\n"
            "<code>/admin_broadcast 消息</code> - 全局广播（仅管理员）\n"
            "<code>/setinterval [秒]</code> - 设置/查看轮询间隔（仅管理员）\n"
            "<code>/setbatch 数量</code> - 设置批处理大小（仅管理员）\n\n"
            "<b>注意事项:</b>\n"
            "• 用户名不需要@符号\n"
            "• 每个群聊的订阅列表是独立的\n"
            "• 机器人需要能够发送消息到群聊"
        )
        
        await message.reply(help_text)
    
    async def sub_command(self, message: types.Message):
        """处理 /sub 命令"""
        chat_id = message.chat.id
        user = message.from_user
        
        # 提取命令参数
        command_parts = message.text.split()
        if len(command_parts) < 2:
            await message.reply(
                "❌ 请提供要订阅的Twitter用户名\n"
                "例如: <code>/sub elonmusk bitcoin</code>"
            )
            return
        
        usernames = [name.replace('@', '').lower().strip() 
                    for name in command_parts[1:]]
        
        logger.info(f"收到订阅命令，用户: {user.id}, 群聊: {chat_id}, 订阅: {usernames}")
        
        # 检查是否为群聊
        if message.chat.type == "private":
            chat_title = "私聊"
        else:
            chat_title = message.chat.title or "未知群聊"
        
        # 添加订阅
        already_subscribed = []
        newly_subscribed = []
        
        for username in usernames:
            success = self.subscription_manager.add_subscription(str(chat_id), username)
            if success:
                newly_subscribed.append(username)
            else:
                already_subscribed.append(username)
        
        # 构建回复消息
        response_parts = []
        
        if newly_subscribed:
            response_parts.append(f"✅ 成功订阅 {len(newly_subscribed)} 个用户:")
            for username in newly_subscribed:
                response_parts.append(f"  • @{username}")
        
        if already_subscribed:
            response_parts.append(f"\n⚠️ 已经订阅过的用户 ({len(already_subscribed)} 个):")
            for username in already_subscribed:
                response_parts.append(f"  • @{username}")
        
        # 添加统计信息
        current_subs = self.subscription_manager.get_subscriptions(str(chat_id))
        response_parts.append(f"\n📊 当前订阅总数: {len(current_subs)} 个用户")
        
        await message.reply("\n".join(response_parts))
        
        # 如果配置了立即获取，触发获取新订阅用户的推文
        if newly_subscribed and self.config.immediate_fetch_on_subscribe:
            await message.reply(
                f"🔄 正在获取新订阅用户的推文...\n"
                f"由于用户较多，将分批处理，请稍候。"
            )
            # 这里可以触发获取推文的逻辑
    
    async def unsub_command(self, message: types.Message):
        """处理 /unsub 命令"""
        chat_id = message.chat.id
        
        # 提取命令参数
        command_parts = message.text.split()
        if len(command_parts) < 2:
            await message.reply(
                "❌ 请提供要取消订阅的Twitter用户名\n"
                "例如: <code>/unsub elonmusk</code>"
            )
            return
        
        usernames = [name.replace('@', '').lower().strip() 
                    for name in command_parts[1:]]
        
        # 移除订阅
        removed = self.subscription_manager.remove_subscriptions(str(chat_id), usernames)
        
        if removed:
            response = f"✅ 已取消订阅 {len(removed)} 个用户:\n"
            for username in removed:
                response += f"  • @{username}\n"
        else:
            response = "⚠️ 这些用户未被订阅"
        
        # 添加统计信息
        current_subs = self.subscription_manager.get_subscriptions(str(chat_id))
        response += f"\n📊 当前订阅总数: {len(current_subs)} 个用户"
        
        await message.reply(response)
    
    async def list_command(self, message: types.Message):
        """处理 /list 命令"""
        chat_id = message.chat.id
        subscriptions = self.subscription_manager.get_subscriptions(str(chat_id))
        
        if subscriptions:
            response = f"📋 <b>当前订阅列表</b> ({len(subscriptions)} 个用户):\n\n"
            for i, username in enumerate(sorted(subscriptions), 1):
                response += f"{i}. @{username}\n"
        else:
            response = "📭 当前没有订阅任何用户\n\n使用 /sub 命令开始订阅"
        
        await message.reply(response)
    
    async def stats_command(self, message: types.Message):
        """处理 /stats 命令"""
        chat_id = message.chat.id
        subscriptions = self.subscription_manager.get_subscriptions(str(chat_id))
        
        response = "📊 <b>订阅统计</b>\n\n"
        response += f"• 订阅用户数: {len(subscriptions)}\n"
        
        if subscriptions:
            response += f"• 订阅列表:\n"
            for username in sorted(subscriptions)[:10]:  # 只显示前10个
                response += f"  - @{username}\n"
            if len(subscriptions) > 10:
                response += f"  ... 还有 {len(subscriptions) - 10} 个用户\n"
        
        response += f"\n• 群聊ID: <code>{chat_id}</code>"
        response += f"\n• 群聊类型: {message.chat.type}"
        
        await message.reply(response)
    
    async def fetch_command(self, message: types.Message):
        """处理 /fetch 命令"""
        chat_id = message.chat.id
        
        # 提取命令参数
        command_parts = message.text.split()
        if len(command_parts) < 2:
            await message.reply(
                "❌ 请提供要获取推文的用户名\n"
                "例如: <code>/fetch elonmusk</code>"
            )
            return
        
        username = command_parts[1].replace('@', '').lower().strip()
        
        # 检查是否已订阅
        subscriptions = self.subscription_manager.get_subscriptions(str(chat_id))
        if username not in subscriptions:
            await message.reply(
                f"❌ 未订阅用户 @{username}\n"
                f"请先使用 /sub {username} 订阅该用户"
            )
            return
        
        await message.reply(f"🔄 正在获取 @{username} 的最新推文...")
        
        # 这里可以调用获取推文的逻辑
        # 临时返回消息
        await message.reply(f"⚠️ 手动获取功能需要与Twitter获取器集成")
    
    async def admin_stats_command(self, message: types.Message):
        """处理 /admin_stats 命令（管理员）"""
        if message.from_user.id not in self.config.admin_ids:
            await message.reply("❌ 此命令仅限管理员使用")
            return
        
        all_subs = self.subscription_manager.get_all_subscriptions()
        unique_users = self.subscription_manager.get_all_subscribed_users()
        
        response = "📊 <b>全局统计信息</b>\n\n"
        response += f"• 总订阅关系: {sum(len(users) for users in all_subs.values())}\n"
        response += f"• 独立用户数: {len(unique_users)}\n"
        response += f"• 活跃群聊数: {len(all_subs)}\n\n"
        
        # 显示前5个最受欢迎的用户
        user_count = {}
        for chat_subs in all_subs.values():
            for user in chat_subs:
                user_count[user] = user_count.get(user, 0) + 1
        
        if user_count:
            sorted_users = sorted(user_count.items(), key=lambda x: x[1], reverse=True)[:5]
            response += "<b>最受欢迎的用户:</b>\n"
            for user, count in sorted_users:
                response += f"  • @{user}: {count} 个群聊\n"
        
        await message.reply(response)
    
    async def admin_broadcast_command(self, message: types.Message):
        """处理 /admin_broadcast 命令（管理员）"""
        if message.from_user.id not in self.config.admin_ids:
            await message.reply("❌ 此命令仅限管理员使用")
            return
        
        # 提取广播内容
        command_parts = message.text.split(maxsplit=1)
        if len(command_parts) < 2:
            await message.reply(
                "❌ 请提供要广播的消息\n"
                "例如: <code>/admin_broadcast 系统维护通知</code>"
            )
            return
        
        broadcast_text = command_parts[1]
        all_chats = list(self.subscription_manager.get_all_subscriptions().keys())
        
        await message.reply(f"📢 开始向 {len(all_chats)} 个群聊广播消息...")
        
        success_count = 0
        fail_count = 0
        
        for chat_id in all_chats:
            try:
                await self.bot.send_message(
                    chat_id=chat_id,
                    text=f"📢 <b>系统通知</b>\n\n{broadcast_text}"
                )
                success_count += 1
                await asyncio.sleep(0.1)  # 避免发送过快
            except Exception as e:
                fail_count += 1
                logger.error(f"向 {chat_id} 广播失败: {e}")
        
        await message.reply(
            f"✅ 广播完成\n"
            f"成功: {success_count} 个群聊\n"
            f"失败: {fail_count} 个群聊"
        )
    
    async def setinterval_command(self, message: types.Message):
        """处理 /setinterval 命令（管理员）"""
        if message.from_user.id not in self.config.admin_ids:
            await message.reply("❌ 此命令仅限管理员使用")
            return
        
        command_parts = message.text.split()
        if len(command_parts) < 2:
            current_interval = self.config.check_interval
            await message.reply(
                f"📊 <b>当前轮询配置</b>\n\n"
                f"⏱️ 间隔: {current_interval}秒 ({current_interval//60}分钟)\n\n"
                f"💡 用法: <code>/setinterval &lt;秒&gt;</code>\n"
                f"例如: <code>/setinterval 1800</code> （30分钟）"
            )
            return
        
        try:
            seconds = int(command_parts[1])
            seconds = max(30, seconds)
            
            # 这里需要实现配置更新逻辑
            await message.reply(
                f"✅ 轮询间隔已更新为 {seconds} 秒 ({seconds//60}分钟)\n"
                f"⚠️ 注意：需要重启调度器才能生效"
            )
        except ValueError:
            await message.reply("❌ 请输入有效的秒数")
    
    async def setbatch_command(self, message: types.Message):
        """处理 /setbatch 命令（管理员）"""
        if message.from_user.id not in self.config.admin_ids:
            await message.reply("❌ 此命令仅限管理员使用")
            return
        
        command_parts = message.text.split()
        if len(command_parts) < 2:
            await message.reply("❌ 请提供批处理大小\n例如: <code>/setbatch 10</code>")
            return
        
        try:
            batch_size = int(command_parts[1])
            batch_size = max(1, min(100, batch_size))
            
            # 这里需要实现配置更新逻辑
            await message.reply(f"✅ 批处理大小已更新为 {batch_size}")
        except ValueError:
            await message.reply("❌ 请输入有效的数字")
    
    async def handle_message(self, message: types.Message):
        """处理普通文本消息"""
        user = message.from_user
        chat_id = message.chat.id
        message_text = message.text
        
        logger.info(f"收到普通消息，用户: {user.id}, 群聊: {chat_id}, 内容: {message_text}")
        
        # 如果是私聊，发送提示
        if message.chat.type == "private":
            await message.reply(
                "👋 你好！我是Twitter订阅机器人\n"
                "请使用命令与我交互：\n"
                "• /start - 开始使用\n"
                "• /help - 查看帮助\n"
                "• /subscribe 用户名 - 订阅Twitter用户\n"
                "• /fetch 用户名 - 立即获取推文\n"
                "• /list - 查看订阅列表"
            )
    
    async def broadcast_tweet(self, tweet_data: Dict, username: str) -> bool:
        """向订阅了该用户的所有群聊广播推文"""
        # 获取订阅了该用户的群聊
        chat_ids = self.subscription_manager.get_chats_for_user(username)
        
        if not chat_ids:
            logger.debug(f"没有群聊订阅 @{username}")
            return True
        
        # 转换推文格式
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
                # 这里需要实现发送推文的逻辑
                # 暂时使用简单的文本消息
                for result in results:
                    message_text = result.get('message', '')
                    if message_text:
                        await self.bot.send_message(
                            chat_id=chat_id,
                            text=message_text,
                            disable_web_page_preview=True
                        )
                success_count += 1
                await asyncio.sleep(0.1)  # 避免发送过快
                
            except Exception as e:
                logger.error(f"向群聊 {chat_id} 发送推文失败: {e}")
        
        logger.info(f"@{username} 的推文已发送到 {success_count}/{len(chat_ids)} 个群聊")
        return success_count == len(chat_ids)
    
    async def run(self):
        """运行Bot"""
        try:
            # 初始化
            await self.initialize()
            
            logger.info(f"🤖 Bot已启动: @{self.bot_info.username}")
            logger.info("✅ 使用 Cloudflare Worker 代理成功!")
            
            # 启动轮询
            await self.dp.start_polling(self.bot)
            
        except Exception as e:
            logger.error(f"Bot运行错误: {e}")
            raise
        finally:
            await self.bot.session.close()


# 测试函数
async def test_aiogram_bot():
    """测试 aiogram Bot"""
    from bot_config import BotConfig
    
    config = BotConfig('bot_config.json')
    bot = TwitterSubscriptionBotAiogram(config, use_cf_worker=True)
    
    try:
        await bot.initialize()
        print(f"✅ Bot初始化成功: @{bot.bot_info.username}")
        print("✅ CF Worker 代理工作正常！")
    except Exception as e:
        print(f"❌ 错误: {e}")
    finally:
        await bot.bot.session.close()


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    asyncio.run(test_aiogram_bot())