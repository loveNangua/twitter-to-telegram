#!/usr/bin/env python3
"""
完整的 Twitter to Telegram Bot - 使用 CF Worker 代理
整合了订阅管理、推文获取和转发功能
"""
import asyncio
import httpx
import json
import logging
from typing import Dict, List, Optional, Any, Set
from datetime import datetime

from subscription_manager import SubscriptionManager
from TwitterToTelegramConverter import TwitterToTelegramConverter
from bot_config import BotConfig

logger = logging.getLogger(__name__)

class TwitterSubscriptionBotCF:
    """使用 CF Worker 的完整 Twitter 订阅 Bot"""
    
    def __init__(self, config: BotConfig):
        self.config = config
        self.token = config.bot_token
        
        # 检测是否使用 CF Worker（通过配置或环境变量控制）
        import os
        use_cf_worker = os.getenv('USE_CF_WORKER', 'true').lower() == 'true'
        
        if use_cf_worker and config.cf_worker_url:
            self.base_url = f"{config.cf_worker_url}/bot{self.token}"
            logger.info(f"使用 CF Worker 代理: {config.cf_worker_url}")
        else:
            self.base_url = f"https://api.telegram.org/bot{self.token}"
            logger.info("使用直接 Telegram API 连接")
        
        # 增加超时时间，特别是对于长轮询
        self.client = httpx.AsyncClient(
            timeout=httpx.Timeout(
                connect=10.0,
                read=60.0,
                write=10.0,
                pool=10.0
            )
        )
        self.bot_info = None
        
        # 核心组件
        self.subscription_manager = SubscriptionManager(config.subscriptions_file)
        self.twitter_converter = TwitterToTelegramConverter(
            max_video_size_mb=config.max_video_size_mb
        )
        
        # Twitter fetcher 将由 bot_main.py 设置
        self.twitter_fetcher = None
        self._scheduler = None
        
        logger.info(f"Bot初始化，使用CF Worker: {config.cf_worker_url or 'https://tgbot.adorerx0107.workers.dev'}")
    
    def set_twitter_fetcher(self, fetcher):
        """设置 Twitter 获取器（由 bot_main.py 调用）"""
        self.twitter_fetcher = fetcher
    
    async def api_call(self, method: str, **kwargs) -> Dict:
        """调用 Telegram API"""
        url = f"{self.base_url}/{method}"
        
        try:
            if kwargs:
                response = await self.client.post(url, json=kwargs)
            else:
                response = await self.client.get(url)
            
            # 检查 HTTP 状态
            if response.status_code != 200:
                logger.error(f"HTTP {response.status_code}: {response.text[:500]}")
                raise Exception(f"HTTP {response.status_code}")
                
            data = response.json()
            
            if not data.get('ok'):
                error_msg = f"API Error: {data.get('description', 'Unknown error')}"
                logger.error(f"{method} 失败: {error_msg}")
                raise Exception(error_msg)
                
            return data.get('result')
            
        except httpx.TimeoutException as e:
            logger.error(f"API调用超时 {method}: {e}")
            raise
        except httpx.HTTPError as e:
            logger.error(f"HTTP错误 {method}: {e}")
            raise
        except json.JSONDecodeError as e:
            logger.error(f"JSON解析错误 {method}: {e}")
            raise
        except Exception as e:
            logger.error(f"API调用失败 {method}: {type(e).__name__}: {e}")
            raise
    
    async def get_me(self) -> Dict:
        """获取 Bot 信息"""
        return await self.api_call('getMe')
    
    async def send_message(self, chat_id: int, text: str, **kwargs) -> Dict:
        """发送消息"""
        try:
            result = await self.api_call(
                'sendMessage',
                chat_id=chat_id,
                text=text,
                parse_mode='HTML',
                disable_web_page_preview=True,
                **kwargs
            )
            logger.debug(f"消息发送成功到 {chat_id}")
            return result
        except Exception as e:
            logger.error(f"发送消息到 {chat_id} 失败: {e}")
            raise
    
    async def send_photo(self, chat_id: int, photo: str, caption: str = None, **kwargs) -> Dict:
        """发送图片"""
        return await self.api_call(
            'sendPhoto',
            chat_id=chat_id,
            photo=photo,
            caption=caption,
            parse_mode='HTML',
            **kwargs
        )
    
    async def send_video(self, chat_id: int, video: str, caption: str = None, **kwargs) -> Dict:
        """发送视频"""
        return await self.api_call(
            'sendVideo',
            chat_id=chat_id,
            video=video,
            caption=caption,
            parse_mode='HTML',
            **kwargs
        )
    
    async def send_media_group(self, chat_id: int, media: List[Dict], **kwargs) -> List[Dict]:
        """发送媒体组"""
        return await self.api_call(
            'sendMediaGroup',
            chat_id=chat_id,
            media=media,
            **kwargs
        )
    
    async def get_updates(self, offset: Optional[int] = None, timeout: int = 25) -> List[Dict]:
        """获取更新"""
        params = {'timeout': timeout}
        if offset:
            params['offset'] = offset
        
        # 直接使用类的 client，它已经有合适的超时设置
        try:
            url = f"{self.base_url}/getUpdates"
            response = await self.client.post(url, json=params)
            
            if response.status_code != 200:
                logger.error(f"getUpdates HTTP {response.status_code}")
                return []
            
            data = response.json()
            if not data.get('ok'):
                logger.error(f"getUpdates 失败: {data.get('description')}")
                return []
            
            return data.get('result', [])
            
        except httpx.TimeoutException as e:
            # 超时是正常的，特别是在长轮询时
            logger.debug(f"getUpdates 超时 (timeout={timeout}s) - 这是正常的")
            return []
        except Exception as e:
            logger.error(f"getUpdates 异常: {type(e).__name__}: {e}")
            return []
    
    async def set_my_commands(self, commands: List[Dict]) -> bool:
        """设置 Bot 命令"""
        return await self.api_call('setMyCommands', commands=commands)
    
    async def delete_webhook(self) -> bool:
        """删除 Webhook"""
        return await self.api_call('setWebhook', url="")
    
    async def initialize(self):
        """初始化 Bot"""
        try:
            # 获取 Bot 信息
            self.bot_info = await self.get_me()
            logger.info(f"Bot已连接: @{self.bot_info['username']}")
            
            # 删除可能存在的 webhook
            await self.delete_webhook()
            logger.info("Webhook已清除")
            
            # 设置命令菜单
            commands = [
                {"command": "start", "description": "开始使用机器人"},
                {"command": "help", "description": "显示帮助信息"},
                {"command": "sub", "description": "订阅Twitter用户"},
                {"command": "unsub", "description": "取消订阅"},
                {"command": "list", "description": "查看订阅列表"},
                {"command": "stats", "description": "查看统计信息"},
                {"command": "fetch", "description": "手动获取推文"},
            ]
            
            # 添加管理员命令
            if self.config.admin_ids:
                admin_commands = commands + [
                    {"command": "admin_stats", "description": "全局统计（管理员）"},
                    {"command": "admin_broadcast", "description": "全局广播（管理员）"},
                    {"command": "setinterval", "description": "设置轮询间隔（管理员）"},
                ]
                # 这里简化处理，设置所有命令
                await self.set_my_commands(admin_commands)
            else:
                await self.set_my_commands(commands)
            
            logger.info("命令菜单已设置")
            
            # 通知管理员
            if self.config.admin_ids:
                for admin_id in self.config.admin_ids:
                    try:
                        await self.send_message(
                            admin_id,
                            f"🤖 Bot已启动！\n"
                            f"Bot: @{self.bot_info['username']}\n"
                            f"使用CF Worker代理成功连接\n"
                            f"时间: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}"
                        )
                    except Exception as e:
                        logger.warning(f"无法通知管理员 {admin_id}: {e}")
            
            return True
            
        except Exception as e:
            logger.error(f"初始化失败: {e}")
            raise
    
    async def handle_message(self, message: Dict):
        """处理消息"""
        chat_id = message['chat']['id']
        text = message.get('text', '')
        user = message.get('from', {})
        
        try:
            if text.startswith('/start'):
                await self.handle_start(chat_id, user)
            elif text.startswith('/help'):
                await self.handle_help(chat_id)
            elif text.startswith('/sub'):
                await self.handle_subscribe(chat_id, text)
            elif text.startswith('/unsub'):
                await self.handle_unsubscribe(chat_id, text)
            elif text.startswith('/list'):
                await self.handle_list(chat_id)
            elif text.startswith('/stats'):
                await self.handle_stats(chat_id)
            elif text.startswith('/fetch'):
                await self.handle_fetch(chat_id, text)
            elif text.startswith('/admin_stats') and user.get('id') in self.config.admin_ids:
                await self.handle_admin_stats(chat_id)
            elif text.startswith('/admin_broadcast') and user.get('id') in self.config.admin_ids:
                await self.handle_admin_broadcast(chat_id, text)
            elif text.startswith('/setinterval') and user.get('id') in self.config.admin_ids:
                await self.handle_setinterval(chat_id, text)
            elif text.startswith('/'):
                await self.send_message(chat_id, "❓ 未知命令，请使用 /help 查看帮助")
                
        except Exception as e:
            logger.error(f"处理消息失败: {e}")
            await self.send_message(chat_id, f"❌ 处理命令时发生错误: {str(e)}")
    
    async def handle_start(self, chat_id: int, user: Dict):
        """处理 /start 命令"""
        welcome_message = (
            f"🤖 <b>Twitter 订阅机器人</b> @{self.bot_info['username']}\n\n"
            "我可以帮你订阅Twitter用户，并将他们的推文转发到这里。\n\n"
            "<b>可用命令:</b>\n"
            "• /sub username - 订阅用户\n"
            "• /unsub username - 取消订阅\n"
            "• /list - 查看当前订阅列表\n"
            "• /stats - 查看订阅统计\n"
            "• /fetch username - 手动获取推文\n"
            "• /help - 显示帮助信息\n\n"
            f"<b>当前聊天ID:</b> <code>{chat_id}</code>\n"
            f"<b>用户:</b> {user.get('first_name', 'Unknown')}"
        )
        await self.send_message(chat_id, welcome_message)
    
    async def handle_help(self, chat_id: int):
        """处理 /help 命令"""
        help_text = (
            "📖 <b>使用说明</b>\n\n"
            "<b>订阅用户:</b>\n"
            "<code>/sub elonmusk bitcoin</code> - 可以同时订阅多个\n\n"
            "<b>取消订阅:</b>\n"
            "<code>/unsub elonmusk</code> - 取消订阅\n\n"
            "<b>查看订阅:</b>\n"
            "<code>/list</code> - 显示当前订阅\n"
            "<code>/stats</code> - 显示统计信息\n\n"
            "<b>手动获取:</b>\n"
            "<code>/fetch elonmusk</code> - 立即获取指定用户的推文\n\n"
            "<b>注意事项:</b>\n"
            "• 用户名不需要@符号\n"
            "• 每个群聊的订阅列表是独立的"
        )
        await self.send_message(chat_id, help_text)
    
    async def handle_subscribe(self, chat_id: int, text: str):
        """处理订阅命令"""
        parts = text.split()
        if len(parts) < 2:
            await self.send_message(
                chat_id,
                "❌ 请提供要订阅的用户名\n例如: <code>/sub elonmusk</code>"
            )
            return
        
        usernames = [name.replace('@', '').lower().strip() for name in parts[1:]]
        
        newly_subscribed = []
        already_subscribed = []
        
        for username in usernames:
            success = self.subscription_manager.add_subscription(str(chat_id), username)
            if success:
                newly_subscribed.append(username)
            else:
                already_subscribed.append(username)
        
        response_parts = []
        if newly_subscribed:
            response_parts.append(f"✅ 成功订阅 {len(newly_subscribed)} 个用户:")
            for username in newly_subscribed:
                response_parts.append(f"  • @{username}")
        
        if already_subscribed:
            response_parts.append(f"\n⚠️ 已经订阅过 {len(already_subscribed)} 个用户:")
            for username in already_subscribed:
                response_parts.append(f"  • @{username}")
        
        current_subs = self.subscription_manager.get_subscriptions(str(chat_id))
        response_parts.append(f"\n📊 当前订阅总数: {len(current_subs)} 个用户")
        
        await self.send_message(chat_id, "\n".join(response_parts))
        
        # 如果配置了立即获取且有Twitter fetcher
        if newly_subscribed and self.config.immediate_fetch_on_subscribe and self.twitter_fetcher:
            await self.send_message(chat_id, "🔄 正在获取新订阅用户的推文...")
            # 这里可以触发获取推文
    
    async def handle_unsubscribe(self, chat_id: int, text: str):
        """处理取消订阅命令"""
        parts = text.split()
        if len(parts) < 2:
            await self.send_message(
                chat_id,
                "❌ 请提供要取消订阅的用户名\n例如: <code>/unsub elonmusk</code>"
            )
            return
        
        usernames = [name.replace('@', '').lower().strip() for name in parts[1:]]
        removed = self.subscription_manager.remove_subscriptions(str(chat_id), usernames)
        
        if removed:
            response = f"✅ 已取消订阅 {len(removed)} 个用户:\n"
            for username in removed:
                response += f"  • @{username}\n"
        else:
            response = "⚠️ 这些用户未被订阅"
        
        current_subs = self.subscription_manager.get_subscriptions(str(chat_id))
        response += f"\n📊 当前订阅总数: {len(current_subs)} 个用户"
        
        await self.send_message(chat_id, response)
    
    async def handle_list(self, chat_id: int):
        """处理列表命令"""
        subscriptions = self.subscription_manager.get_subscriptions(str(chat_id))
        
        if subscriptions:
            response = f"📋 <b>当前订阅列表</b> ({len(subscriptions)} 个用户):\n\n"
            for i, username in enumerate(sorted(subscriptions), 1):
                response += f"{i}. @{username}\n"
        else:
            response = "📭 当前没有订阅任何用户\n\n使用 /sub 命令开始订阅"
        
        await self.send_message(chat_id, response)
    
    async def handle_stats(self, chat_id: int):
        """处理统计命令"""
        subscriptions = self.subscription_manager.get_subscriptions(str(chat_id))
        
        response = "📊 <b>订阅统计</b>\n\n"
        response += f"• 订阅用户数: {len(subscriptions)}\n"
        
        if subscriptions:
            response += f"• 订阅列表:\n"
            for username in sorted(subscriptions)[:10]:
                response += f"  - @{username}\n"
            if len(subscriptions) > 10:
                response += f"  ... 还有 {len(subscriptions) - 10} 个用户\n"
        
        response += f"\n• 群聊ID: <code>{chat_id}</code>"
        
        await self.send_message(chat_id, response)
    
    async def handle_fetch(self, chat_id: int, text: str):
        """处理手动获取命令"""
        parts = text.split()
        if len(parts) < 2:
            await self.send_message(
                chat_id,
                "❌ 请提供要获取推文的用户名\n例如: <code>/fetch elonmusk</code>"
            )
            return
        
        username = parts[1].replace('@', '').lower().strip()
        
        subscriptions = self.subscription_manager.get_subscriptions(str(chat_id))
        if username not in subscriptions:
            await self.send_message(
                chat_id,
                f"❌ 未订阅用户 @{username}\n请先使用 /sub {username} 订阅"
            )
            return
        
        await self.send_message(chat_id, f"🔄 正在获取 @{username} 的最新推文...")
        
        # 如果有Twitter fetcher，执行获取
        if self.twitter_fetcher:
            try:
                tweets = await self.twitter_fetcher.fetch_user_tweets(username, limit=5)
                if tweets:
                    await self.send_message(chat_id, f"✅ 获取到 {len(tweets)} 条推文，正在处理...")
                    # 这里应该调用推文处理和发送逻辑
                else:
                    await self.send_message(chat_id, f"⚠️ 没有获取到 @{username} 的新推文")
            except Exception as e:
                await self.send_message(chat_id, f"❌ 获取推文失败: {str(e)}")
        else:
            await self.send_message(chat_id, "⚠️ Twitter获取器未初始化")
    
    async def handle_admin_stats(self, chat_id: int):
        """处理管理员统计命令"""
        all_subs = self.subscription_manager.get_all_subscriptions()
        unique_users = self.subscription_manager.get_all_subscribed_users()
        
        response = "📊 <b>全局统计信息</b>\n\n"
        response += f"• 总订阅关系: {sum(len(users) for users in all_subs.values())}\n"
        response += f"• 独立用户数: {len(unique_users)}\n"
        response += f"• 活跃群聊数: {len(all_subs)}\n\n"
        
        # 最受欢迎的用户
        user_count = {}
        for chat_subs in all_subs.values():
            for user in chat_subs:
                user_count[user] = user_count.get(user, 0) + 1
        
        if user_count:
            sorted_users = sorted(user_count.items(), key=lambda x: x[1], reverse=True)[:5]
            response += "<b>最受欢迎的用户:</b>\n"
            for user, count in sorted_users:
                response += f"  • @{user}: {count} 个群聊\n"
        
        await self.send_message(chat_id, response)
    
    async def handle_admin_broadcast(self, chat_id: int, text: str):
        """处理管理员广播命令"""
        parts = text.split(maxsplit=1)
        if len(parts) < 2:
            await self.send_message(
                chat_id,
                "❌ 请提供要广播的消息\n例如: <code>/admin_broadcast 系统维护通知</code>"
            )
            return
        
        broadcast_text = parts[1]
        all_chats = list(self.subscription_manager.get_all_subscriptions().keys())
        
        await self.send_message(chat_id, f"📢 开始向 {len(all_chats)} 个群聊广播...")
        
        success_count = 0
        fail_count = 0
        
        for target_chat_id in all_chats:
            try:
                await self.send_message(
                    int(target_chat_id),
                    f"📢 <b>系统通知</b>\n\n{broadcast_text}"
                )
                success_count += 1
                await asyncio.sleep(0.1)
            except Exception as e:
                fail_count += 1
                logger.error(f"向 {target_chat_id} 广播失败: {e}")
        
        await self.send_message(
            chat_id,
            f"✅ 广播完成\n成功: {success_count} 个群聊\n失败: {fail_count} 个群聊"
        )
    
    async def handle_setinterval(self, chat_id: int, text: str):
        """处理设置间隔命令"""
        parts = text.split()
        if len(parts) < 2:
            current_interval = self.config.check_interval
            await self.send_message(
                chat_id,
                f"📊 <b>当前轮询配置</b>\n\n"
                f"⏱️ 间隔: {current_interval}秒 ({current_interval//60}分钟)\n\n"
                f"💡 用法: <code>/setinterval 秒数</code>\n"
                f"例如: <code>/setinterval 1800</code> （30分钟）"
            )
            return
        
        try:
            seconds = int(parts[1])
            seconds = max(30, seconds)
            
            # 更新配置
            self.config.check_interval = seconds
            
            # 如果有调度器，更新它
            if self._scheduler:
                self._scheduler.check_interval = seconds
            
            await self.send_message(
                chat_id,
                f"✅ 轮询间隔已更新为 {seconds} 秒 ({seconds//60}分钟)"
            )
        except ValueError:
            await self.send_message(chat_id, "❌ 请输入有效的秒数")
    
    async def broadcast_tweet(self, tweet_data: Dict, username: str) -> bool:
        """向订阅了该用户的所有群聊广播推文"""
        # 获取订阅了该用户的群聊
        chat_ids = self.subscription_manager.get_chats_for_user(username)
        
        if not chat_ids:
            logger.debug(f"没有群聊订阅 @{username}")
            return True
        
        # 转换推文格式
        try:
            converted_tweets = await self.twitter_converter.convert_async(tweet_data)
        except Exception as e:
            logger.error(f"转换 @{username} 的推文失败: {e}")
            return False
        
        if not converted_tweets:
            logger.warning(f"无法转换 @{username} 的推文")
            return False
        
        # 向每个群聊发送推文
        success_count = 0
        failed_chats = []
        
        for chat_id in chat_ids:
            chat_success = False
            try:
                # 遍历每个转换后的推文
                for tweet in converted_tweets:
                    # 发送文本消息
                    message_text = tweet.get('message', '')
                    if message_text:
                        await self.send_message(int(chat_id), message_text)
                    else:
                        logger.warning(f"跳过空文本消息")
                        continue
                    
                    # 处理媒体
                    media_items = tweet.get('media', [])
                    for media in media_items:
                        media_type = media.get('type')
                        media_url = media.get('url')
                        
                        if not media_url:
                            logger.warning(f"跳过无URL的{media_type}媒体")
                            continue
                        
                        if media_type == 'photo':
                            await self.send_photo(int(chat_id), media_url, caption="")
                            
                        elif media_type == 'video':
                            # 直接发送视频
                            await self.send_video(int(chat_id), media_url, caption="")
                            
                        elif media_type == 'video_link':
                            # 视频过大，发送链接+缩略图
                            thumbnail = media.get('thumbnail')
                            if thumbnail:
                                # 发送缩略图作为预览
                                await self.send_photo(
                                    int(chat_id), 
                                    thumbnail, 
                                    caption=f"🎬 视频过大，请点击链接查看：\n{media_url}"
                                )
                            else:
                                # 只发送链接
                                link_msg = f"🎬 视频链接：{media_url}"
                                await self.send_message(int(chat_id), link_msg)
                                
                        elif media_type == 'animation':
                            # GIF
                            await self.send_video(int(chat_id), media_url, caption="")
                            
                        elif media_type == 'document':
                            # 图片过大或格式不支持，作为文档发送
                            # 暂时发送链接
                            link_msg = f"📄 文件链接：{media_url}"
                            await self.send_message(int(chat_id), link_msg)
                        
                        # 媒体间延迟
                        await asyncio.sleep(0.3)
                    
                    # 推文间延迟
                    await asyncio.sleep(0.2)
                
                chat_success = True
                success_count += 1
                logger.info(f"成功发送到群聊 {chat_id}")
                
            except Exception as e:
                logger.error(f"向群聊 {chat_id} 发送 @{username} 的推文失败: {e}")
                failed_chats.append(str(chat_id))
        
        if failed_chats:
            logger.warning(f"发送失败的群聊: {', '.join(failed_chats)}")
        
        logger.info(f"@{username} 的推文实际发送到 {success_count}/{len(chat_ids)} 个群聊")
        return success_count > 0  # 至少有一个成功就返回True
    
    async def run_polling(self):
        """运行轮询模式"""
        logger.info("开始轮询接收消息...")
        offset = None
        error_count = 0
        max_errors = 10
        
        while True:
            try:
                # 使用正常的长轮询 timeout
                updates = await self.get_updates(offset=offset, timeout=25)
                
                # 重置错误计数
                if updates:
                    error_count = 0
                
                for update in updates:
                    offset = update['update_id'] + 1
                    
                    # 处理消息
                    if 'message' in update:
                        try:
                            await self.handle_message(update['message'])
                        except Exception as e:
                            logger.error(f"处理消息失败: {e}")
                
                # 没有更新时的短暂延迟
                if not updates:
                    await asyncio.sleep(1)
                        
            except KeyboardInterrupt:
                logger.info("收到中断信号")
                break
            except Exception as e:
                error_count += 1
                logger.error(f"轮询错误 ({error_count}/{max_errors}): {type(e).__name__}: {e}")
                
                # 错误过多时增加延迟
                if error_count >= max_errors:
                    logger.warning(f"连续错误达到{max_errors}次，等待30秒")
                    await asyncio.sleep(30)
                    error_count = 0
                else:
                    await asyncio.sleep(5)
    
    async def stop(self):
        """停止 Bot"""
        logger.info("正在停止Bot...")
        await self.client.aclose()
        logger.info("Bot已停止")