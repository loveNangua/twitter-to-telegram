import asyncio
import sys
import os
import aiohttp
import aiofiles
import logging
import re
import html
from typing import List, Dict, Optional, Set
from pathlib import Path
from telegram import Bot, InputMediaPhoto, InputMediaVideo, InputMediaAnimation, InputMediaDocument, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.constants import ParseMode
from telegram.error import TelegramError, BadRequest, TimedOut, NetworkError, RetryAfter
import httpx
from telegram.request import HTTPXRequest
from contextlib import ExitStack

from media_worker import MediaProcessingManager
from smart_media_downloader import PreparedVideo

logger = logging.getLogger(__name__)


class TelegramSender:
    """Telegram消息发送器，处理媒体和消息发送"""
    
    def __init__(self, config):
        self.config = config

        # 创建自定义的HTTP请求配置
        telegram_config = getattr(config, 'telegram_config', {})
        self.request_timeout = getattr(config, 'request_timeout', 60)

        # 获取代理配置 - 但自建Bot API不使用代理
        proxy_url = None
        if not config.use_local_bot_api:
            # 只有使用官方API时才使用代理
            if hasattr(config, 'get_proxy_url'):
                proxy_url = config.get_proxy_url()
            if not proxy_url:
                proxy_url = self.auto_detect_proxy()

        request_kwargs = {
            'pool_timeout': telegram_config.get('pool_timeout', 120),
            'read_timeout': telegram_config.get('read_timeout', 60),
            'write_timeout': telegram_config.get('write_timeout', 60),
            'connect_timeout': telegram_config.get('connect_timeout', 30),
            'connection_pool_size': telegram_config.get('pool_size', 20)
        }

        if config.use_local_bot_api:
            # 大文件上传需要更长的超时时间
            if request_kwargs['read_timeout'] < 300:
                logger.info("自建Bot API启用，提升 read_timeout 至 300s 以支持大文件上传")
                request_kwargs['read_timeout'] = 300
            if request_kwargs['write_timeout'] < 300:
                logger.info("自建Bot API启用，提升 write_timeout 至 300s 以支持大文件上传")
                request_kwargs['write_timeout'] = 300
            if request_kwargs['pool_timeout'] < 300:
                request_kwargs['pool_timeout'] = 300

        if proxy_url:
            request_kwargs['proxy'] = proxy_url
            logger.info(f"通过代理访问 Telegram API: {proxy_url}")
        elif config.use_local_bot_api:
            logger.info(f"自建Bot API不使用代理，直接连接")

        request = HTTPXRequest(**request_kwargs)

        # 创建 Bot 实例
        # 如果使用自建Bot API，修改base_url
        if config.use_local_bot_api:
            # 确保 base_url 末尾包含 /bot，避免拼接 token 时路径错误
            base_url = (config.local_bot_api_url or "").rstrip("/")
            if not base_url:
                raise ValueError("use_local_bot_api 为 True 但 local_bot_api_url 未配置")
            if not base_url.endswith("/bot"):
                base_url = f"{base_url}/bot"
                logger.warning(
                    "local_bot_api_url 未包含 '/bot'，已自动补全: %s",
                    base_url,
                )

            self.bot = Bot(token=config.bot_token, base_url=base_url, request=request)
            logger.info(f"✅ 使用自建Bot API: {base_url}")
        else:
            self.bot = Bot(token=config.bot_token, request=request)
            logger.info("📡 使用官方Telegram API")

        self.session = None

        # 从配置获取文件大小限制（字节）
        self.MAX_PHOTO_SIZE = config.max_photo_size_mb * 1024 * 1024
        self.MAX_VIDEO_SIZE = config.max_video_size_mb * 1024 * 1024
        self.MAX_ANIMATION_SIZE = config.max_animation_size_mb * 1024 * 1024

        # 从配置获取媒体组限制
        self.MAX_MEDIA_GROUP_SIZE = config.max_media_group_size

        # 重试配置
        self.retry_attempts = config.retry_attempts
        self.retry_delay = config.retry_delay
        # 统一限速改为按 chat 控制，默认 1.0s
        self.chat_rate_limit_sec = getattr(config, 'chat_rate_limit_sec', 1.0)
        self._last_sent_at = {}

        # 初始化媒体处理管理器
        if config.enable_smart_download:
            concurrency = config.media_worker_concurrency if hasattr(config, 'media_worker_concurrency') else 1
            self.media_manager = MediaProcessingManager(config, concurrency=concurrency)
            logger.info("✅ 智能视频下载已启用，后台并发: %s", concurrency)
        else:
            self.media_manager = None
            logger.info("⚠️ 智能视频下载未启用")

        upload_concurrency = getattr(config, 'media_upload_concurrency', 1)
        self._upload_semaphore = asyncio.Semaphore(max(1, upload_concurrency))
        self._pending_upload_tasks: Set[asyncio.Task] = set()
        logger.info("后台视频上传并发限制: %s", max(1, upload_concurrency))
    

    def auto_detect_proxy(self):
        """自动检测系统代理"""
        # 检查环境变量
        for env in ['HTTPS_PROXY', 'https_proxy', 'HTTP_PROXY', 'http_proxy']:
            proxy = os.environ.get(env)
            if proxy:
                logger.info(f"使用环境变量代理 {env}: {proxy}")
                return proxy
        
        # 在 macOS 上检测 TUN 模式代理
        if sys.platform == "darwin":
            # 检查常见的代理端口
            import socket
            common_ports = [
                ("http://127.0.0.1:7890", 7890),  # Clash
                ("http://127.0.0.1:8001", 8001),  # V2Ray
                ("http://127.0.0.1:1087", 1087),  # ShadowsocksX-NG
            ]
            
            for proxy_url, port in common_ports:
                try:
                    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
                    sock.settimeout(0.5)
                    result = sock.connect_ex(('127.0.0.1', port))
                    sock.close()
                    if result == 0:
                        logger.info(f"检测到代理端口 {port} 开启，使用 {proxy_url}")
                        return proxy_url
                except:
                    continue
        
        return None

    async def _retry_on_network_error(self, func, *args, **kwargs):
        """网络错误重试装饰器"""
        last_error = None

        for attempt in range(self.retry_attempts):
            try:
                result = await func(*args, **kwargs)
                if attempt > 0:
                    logger.info(f"重试成功，尝试次数: {attempt + 1}")
                return result
            except RetryAfter as e:
                # Telegram 明确的限流异常，必须等待指定秒数
                wait = int(getattr(e, 'retry_after', 0) or 0)
                if wait <= 0:
                    wait = self.retry_delay
                logger.warning(f"受到Telegram限流，{wait}s后重试: {e}")
                await asyncio.sleep(wait + 1)
                continue
            except (NetworkError, TimedOut, TelegramError, httpx.RemoteProtocolError, httpx.ReadError, httpx.ConnectError) as e:
                last_error = e
                error_str = str(e)
                # 检查是否为需要重试的网络错误
                should_retry = any(keyword in error_str for keyword in [
                    "Pool timeout", "ReadError", "NetworkError", "RemoteProtocolError", 
                    "Server disconnected", "ConnectError", "Connection reset"
                ])
                
                # 额外处理：文案形式的限流错误（BadRequest: Flood control exceeded. Retry in N seconds）
                if ("Flood control exceeded" in error_str) or ("Retry in" in error_str):
                    import re
                    m = re.search(r"Retry in (\d+) seconds?", error_str)
                    wait = int(m.group(1)) if m else self.retry_delay
                    logger.warning(f"受到Telegram限流，{wait}s后重试: {e}")
                    await asyncio.sleep(wait + 1)
                    continue
                
                if should_retry:
                    if attempt < self.retry_attempts - 1:
                        wait_time = self.retry_delay * (2 ** attempt)  # 指数退避
                        logger.warning(f"网络错误，{wait_time}秒后重试 (尝试 {attempt + 1}/{self.retry_attempts}): {e}")
                        await asyncio.sleep(wait_time)
                        continue
                else:
                    # 非网络错误，不重试
                    raise
            except Exception as e:
                # 其他错误，不重试
                raise
        
        # 所有重试都失败了
        logger.error(f"重试 {self.retry_attempts} 次后仍然失败: {last_error}")
        raise last_error

    async def _throttle_chat(self, chat_id: str):
        """按 chat 限速，确保两次发送间隔 >= chat_rate_limit_sec"""
        import time
        now = time.monotonic()
        last = self._last_sent_at.get(chat_id, 0)
        gap = self.chat_rate_limit_sec - (now - last)
        if gap > 0:
            await asyncio.sleep(gap)
        self._last_sent_at[chat_id] = time.monotonic()

    def _track_background_task(self, task: asyncio.Task):
        """记录后台任务，方便统一等待"""
        self._pending_upload_tasks.add(task)
        logger.debug("后台上传任务登记，当前待处理: %d", len(self._pending_upload_tasks))

        def _cleanup(fut: asyncio.Task):
            self._pending_upload_tasks.discard(fut)
            if fut.cancelled():
                return
            exc = fut.exception()
            if exc:
                logger.error(f"后台视频上传任务失败: {exc}")
            else:
                logger.debug("后台上传任务完成，剩余: %d", len(self._pending_upload_tasks))

        task.add_done_callback(_cleanup)
    
    def _escape_markdown(self, text: str) -> str:
        """转义Markdown特殊字符"""
        # Telegram MarkdownV1的特殊字符
        special_chars = r'_*[]()~`>#+-=|{}.!'
        for char in special_chars:
            text = text.replace(char, f'\\{char}')
        return text
    
    def _clean_markdown_message(self, message: str) -> str:
        """清理消息中的Markdown特殊字符，确保干净显示"""
        try:
            # 首先检查字符编码问题
            try:
                # 确保消息是有效的UTF-8
                message.encode('utf-8').decode('utf-8')
            except UnicodeError:
                logger.warning("检测到字符编码问题，清理特殊字符")
                message = message.encode('utf-8', errors='ignore').decode('utf-8')
            
            # 智能清理Markdown字符，保持可读性
            # 这些字符通常起分隔作用，用空格替换
            separator_chars = ['_', '(', ')', '[', ']', '{', '}', '|', '\\']
            
            # 这些字符直接移除
            remove_chars = ['*', '~', '`', '>', '<', '=']
            
            # 用空格替换分隔符字符
            for char in separator_chars:
                message = message.replace(char, ' ')
            
            # 直接移除格式字符
            for char in remove_chars:
                message = message.replace(char, '')
            
            # 处理多个连续的#号（保留单个#）
            message = re.sub(r'#{2,}', '#', message)
            
            # 清理可能有问题的字符组合
            problematic_patterns = [
                r'\s+',  # 多个空格变成单个空格
                r'\n{3,}',  # 多个换行符
                r'\.{3,}',  # 多个连续的点号
                r'!{2,}',  # 多个感叹号
                r'\?{2,}',  # 多个问号
            ]
            
            for pattern in problematic_patterns:
                if pattern == r'\s+':
                    message = re.sub(pattern, ' ', message)
                elif pattern == r'\n{3,}':
                    message = re.sub(pattern, '\n\n', message)
                else:
                    message = re.sub(pattern, lambda m: m.group(0)[:2], message)
            
            # 清理首尾空格
            message = message.strip()
            
            return message
            
        except Exception as e:
            logger.warning(f"清理Markdown失败: {e}")
            # 如果清理失败，使用最安全的方式：只保留安全字符
            try:
                # 只保留字母、数字、空格、中文、基本标点和常见emoji
                safe_chars = re.sub(r'[^\w\s\u4e00-\u9fff\U0001F600-\U0001F64F\U0001F300-\U0001F5FF\U0001F680-\U0001F6FF\U0001F1E0-\U0001F1FF.,!?:;#@\n-]', '', message)
                # 处理连续空格
                safe_chars = ' '.join(safe_chars.split())
                return safe_chars
            except Exception as e2:
                logger.error(f"最终清理也失败: {e2}")
                # 最后的保底：返回基本的ASCII文本
                ascii_safe = ''.join(c for c in message if ord(c) < 128 and c.isalnum() or c.isspace() or c in '.,!?:;#@-')
                return ' '.join(ascii_safe.split())
    
    def _create_video_buttons(self, video_links: List[Dict]):
        """创建视频观看按钮"""
        from telegram import InlineKeyboardButton, InlineKeyboardMarkup
        
        keyboard_buttons = []
        for video_link in video_links:
            # 格式化视频时长
            duration_ms = video_link.get('duration_ms', 0)
            if duration_ms > 0:
                duration_seconds = duration_ms // 1000
                minutes = duration_seconds // 60
                seconds = duration_seconds % 60
                duration_str = f"{minutes:02d}:{seconds:02d}"
            else:
                duration_str = "未知"
            
            # 构建按钮文本 - 简化版本
            button_text = f"📹 观看视频 ({duration_str})"
            
            # 添加按钮到键盘
            keyboard_buttons.append([InlineKeyboardButton(text=button_text, url=video_link['url'])])
        
        return InlineKeyboardMarkup(keyboard_buttons)
    
    async def __aenter__(self):
        """异步上下文管理器入口"""
        self.session = aiohttp.ClientSession()
        return self
    
    async def __aexit__(self, exc_type, exc_val, exc_tb):
        """异步上下文管理器出口"""
        if self.session:
            await self.session.close()
            self.session = None
    
    async def send_tweet(self, chat_id: str, tweet_result: Dict) -> bool:
        """
        发送单条推文到指定群聊
        
        Args:
            chat_id: 群聊ID
            tweet_result: 转换后的推文数据
            
        Returns:
            发送是否成功
        """
        try:
            # 按 chat 做限速，避免上层重复 sleep
            await self._throttle_chat(chat_id)

            # 使用原始消息文本，并在发送前做HTML转义以保持显示稳定
            message = tweet_result['message']
            escaped_message = html.escape(message)
            media_list = tweet_result['media']
            
            # 仅当存在大视频外链时，准备按钮
            video_links = [m for m in media_list if m['type'] == 'video_link']
            reply_markup = None
            
            if video_links:
                # 创建“观看视频”按钮（指向外部大视频链接）
                reply_markup = self._create_video_buttons(video_links)
            
            if not media_list:
                # 纯文本消息
                await self._retry_on_network_error(
                    self.bot.send_message,
                    chat_id=chat_id,
                    text=escaped_message,
                    parse_mode=ParseMode.HTML,
                    disable_web_page_preview=True,
                    reply_markup=reply_markup
                )
            else:
                # 有媒体的消息
                await self._send_message_with_media(chat_id, message, media_list, reply_markup)
            
            logger.info(f"成功发送推文到群聊 {chat_id}")
            return True
            
        except TelegramError as e:
            logger.error(f"发送推文到群聊 {chat_id} 失败: {e}")
            return False
        except Exception as e:
            logger.error(f"发送推文时发生未知错误: {e}")
            return False
    
    async def _send_message_with_media(self, chat_id: str, message: str, media_list: List[Dict], reply_markup=None):
        """发送带媒体的消息"""
        # HTML转义，避免特殊字符导致的解析问题，同时保留换行
        escaped_message = html.escape(message)
        
        # 分离不同类型的媒体
        photos = [m for m in media_list if m['type'] == 'photo']
        videos = [m for m in media_list if m['type'] == 'video']
        animations = [m for m in media_list if m['type'] == 'animation']
        video_links = [m for m in media_list if m['type'] == 'video_link']
        
        # 优先场景1：存在大视频链接 → 发送一条"图片(缩略图)+完整文字+按钮"的单条消息
        if video_links:
            thumbnail_url = video_links[0].get('thumbnail') or (photos[0]['url'] if photos else None)
            try:
                if thumbnail_url:
                    await self._retry_on_network_error(
                        self.bot.send_photo,
                        chat_id=chat_id,
                        photo=thumbnail_url,
                        caption=escaped_message,
                        parse_mode=ParseMode.HTML,
                        reply_markup=reply_markup
                    )
                else:
                    # 没有缩略图时，发送纯文本但带按钮
                    await self._retry_on_network_error(
                        self.bot.send_message,
                        chat_id=chat_id,
                        text=escaped_message,
                        parse_mode=ParseMode.HTML,
                        disable_web_page_preview=True,
                        reply_markup=reply_markup
                    )
                # 成功发送后直接返回，不再处理其他媒体
                return
            except Exception as e:
                logger.error(f"发送带按钮的缩略图消息失败: {e}")
                # 失败时不发送任何内容，直接返回错误
                return
        
        # 优先场景2：仅有一个可直接发送的视频且需要按钮 → 作为单条视频消息发送并附加按钮
        if reply_markup and len(videos) == 1 and not photos and not animations and not video_links:
            try:
                await self._retry_on_network_error(
                    self.bot.send_video,
                    chat_id=chat_id,
                    video=videos[0]['url'],
                    caption=escaped_message,
                    parse_mode=ParseMode.HTML,
                    reply_markup=reply_markup,
                    read_timeout=self.request_timeout,
                    write_timeout=self.request_timeout
                )
                return
            except Exception as e:
                logger.error(f"发送带按钮的视频消息失败: {e}")
                # 失败时不发送任何内容，直接返回错误
                return
        
        # 常规路径：组装媒体组（图片、视频、动图）
        
        # 处理媒体组（图片+视频）
        media_group = []
        
        # 如果之前有video_links但失败了，需要过滤掉已经用作缩略图的图片
        filtered_photos = photos
        if video_links and photos:
            # 如果第一张图片被用作了缩略图，跳过它
            thumbnail_url = video_links[0].get('thumbnail')
            if not thumbnail_url and photos:
                # 没有专门的缩略图，使用了第一张图片作为缩略图
                filtered_photos = photos[1:]  # 跳过第一张图片
        
        # 添加图片到媒体组（支持文档类型）
        for i, photo in enumerate(filtered_photos[:self.MAX_MEDIA_GROUP_SIZE]):
            try:
                if photo.get('type') == 'document':
                    # 大图片或不支持格式作为文档发送
                    from telegram import InputMediaDocument
                    media_group.append(InputMediaDocument(
                        media=photo['url'],
                        caption=escaped_message if i == 0 and len(media_group) == 0 else None,
                        parse_mode=ParseMode.HTML
                    ))
                else:
                    # 正常图片
                    media_group.append(InputMediaPhoto(
                        media=photo['url'],
                        caption=escaped_message if i == 0 and len(media_group) == 0 else None,
                        parse_mode=ParseMode.HTML
                    ))
            except Exception as e:
                logger.warning(f"添加图片到媒体组失败: {e}")
        
        # 添加视频到媒体组（如果还有空间）
        remaining_slots = self.MAX_MEDIA_GROUP_SIZE - len(media_group)
        for i, video in enumerate(videos[:remaining_slots]):
            try:
                media_group.append(InputMediaVideo(
                    media=video['url'],
                    caption=escaped_message if i == 0 and len(media_group) == 0 else None,
                    parse_mode=ParseMode.HTML
                ))
            except Exception as e:
                logger.warning(f"添加视频到媒体组失败: {e}")
        
        total_items = len(media_group)
        
        # 发送媒体组（1项或多项都使用媒体组API）
        if total_items >= 1:
            try:
                # 如果有视频按钮，不在媒体组上设置caption，而是后续单独发送完整消息
                if not reply_markup:
                    # 没有视频按钮时，正常在第一个媒体上设置caption
                    if not any(m.caption for m in media_group):
                        media_group[0].caption = message
                
                await self._retry_on_network_error(
                    self.bot.send_media_group,
                    chat_id=chat_id,
                    media=media_group
                )
                
                # 如果有按钮（视频链接），发送包含完整内容和按钮的消息
                if reply_markup:
                    await self._retry_on_network_error(
                        self.bot.send_message,
                        chat_id=chat_id,
                        text=escaped_message,
                        reply_markup=reply_markup,
                        parse_mode=ParseMode.HTML,
                        disable_web_page_preview=True
                    )
                    
            except Exception as e:
                error_msg = str(e)
                # 如果是Telegram无法访问URL的错误，降低日志级别（这是正常的，会自动降级处理）
                if "webpage_media_empty" in error_msg or "webpage_curl_failed" in error_msg:
                    logger.warning(f"Telegram无法直接访问媒体URL（将自动降级）: {e}")
                else:
                    logger.error(f"发送媒体组失败: {e}")

                # 降级为单独发送，必须确保成功
                group_success = await self._send_media_group_with_local_files(
                    chat_id,
                    message,
                    escaped_message,
                    media_list,
                    filtered_photos,
                    videos,
                    reply_markup
                )
                if group_success:
                    return

                success = await self._send_media_individually_with_fallback(chat_id, message, media_list, reply_markup)
                if not success:
                    # 最终保底：发送视频链接
                    await self._send_media_as_links_fallback(chat_id, message, media_list, reply_markup)
                return
        
        # 单独发送GIF动画
        for animation in animations:
            try:
                await self._retry_on_network_error(
                    self.bot.send_animation,
                    chat_id=chat_id,
                    animation=animation['url'],
                    caption=escaped_message if not media_group else None,
                    parse_mode=ParseMode.HTML
                )
            except Exception as e:
                logger.warning(f"发送GIF失败: {e}")
        
        # 处理过大的视频 - 不再单独处理，而是集成到主消息中
        # 过大的视频将通过媒体组的方式处理
        
        # 如果没有可发送的媒体，尝试最终保底方案
        if not media_group and not animations:
            logger.warning(f"没有可直接发送的媒体，使用链接保底方案")
            await self._send_media_as_links_fallback(chat_id, message, media_list, reply_markup)
            return
    
    async def _send_media_individually_with_fallback(self, chat_id: str, message: str, media_list: List[Dict], reply_markup=None) -> bool:
        """单独发送每个媒体文件，带智能回退（改进的降级方案）"""
        message_sent = False
        escaped_message = html.escape(message)
        
        for i, media in enumerate(media_list):
            try:
                caption = message if i == 0 else None
                escaped_caption = html.escape(caption) if caption else None
                
                if media['type'] == 'photo':
                    try:
                        await self._retry_on_network_error(
                            self.bot.send_photo,
                            chat_id=chat_id,
                            photo=media['url'],
                            caption=escaped_caption,
                            parse_mode=ParseMode.HTML
                        )
                        message_sent = True
                    except Exception as e:
                        logger.warning(f"图片发送失败，尝试作为文档发送: {e}")
                        # 回退到文档发送
                        try:
                            await self._retry_on_network_error(
                                self.bot.send_document,
                                chat_id=chat_id,
                                document=media['url'],
                                caption=escaped_caption,
                                parse_mode=ParseMode.HTML
                            )
                            message_sent = True
                        except Exception as e2:
                            logger.error(f"文档发送也失败: {e2}")
                
                elif media['type'] == 'document':
                    # 直接作为文档发送
                    try:
                        await self._retry_on_network_error(
                            self.bot.send_document,
                            chat_id=chat_id,
                            document=media['url'],
                            caption=escaped_caption,
                            parse_mode=ParseMode.HTML
                        )
                        message_sent = True
                    except Exception as e:
                        logger.error(f"文档发送失败: {e}")
                
                elif media['type'] == 'video':
                    smart_download_required = media.get('requires_download', False)

                    if smart_download_required:
                        logger.info("视频标记为智能下载模式，先尝试下载并发送")

                        if self.media_manager:
                            scheduled = await self._send_video_with_smart_download(
                                chat_id,
                                media,
                                escaped_caption,
                                reply_markup
                            )
                            if scheduled:
                                message_sent = True
                                continue
                            logger.warning("智能下载任务未能调度，将尝试回退方案")
                        else:
                            logger.warning("视频需要智能下载，但下载器未启用，将使用回退方案")

                        fallback_reason = media.get('fallback_reason') or '视频过大'
                        logger.warning(f"降级为链接模式: {fallback_reason}")
                        if await self._send_video_link_fallback(chat_id, media, escaped_caption):
                            message_sent = True
                        continue

                    try:
                        await self._retry_on_network_error(
                            self.bot.send_video,
                            chat_id=chat_id,
                            video=media['url'],
                            caption=escaped_caption,
                            parse_mode=ParseMode.HTML,
                            read_timeout=self.request_timeout,
                            write_timeout=self.request_timeout
                        )
                        message_sent = True
                    except Exception as e:
                        logger.warning(f"视频直传失败: {e}")

                        if self.media_manager:
                            scheduled = await self._send_video_with_smart_download(
                                chat_id,
                                media,
                                escaped_caption,
                                reply_markup
                            )
                            if scheduled:
                                message_sent = True
                                continue

                        fallback_reason = media.get('fallback_reason') or '视频直传失败'
                        logger.warning(f"降级为链接模式: {fallback_reason}")
                        if await self._send_video_link_fallback(chat_id, media, escaped_caption):
                            message_sent = True
                
                elif media['type'] == 'animation':
                    try:
                        await self._retry_on_network_error(
                            self.bot.send_animation,
                            chat_id=chat_id,
                            animation=media['url'],
                            caption=escaped_caption,
                            parse_mode=ParseMode.HTML
                        )
                        message_sent = True
                    except Exception as e:
                        logger.warning(f"动画发送失败: {e}")
                
            except Exception as e:
                logger.warning(f"单独发送媒体失败: {e}")
        
        # 如果有按钮（视频链接），发送包含完整内容和按钮的消息
        if reply_markup and message_sent:
            try:
                await self._retry_on_network_error(
                    self.bot.send_message,
                    chat_id=chat_id,
                    text=escaped_message,
                    reply_markup=reply_markup,
                    parse_mode=ParseMode.HTML,
                    disable_web_page_preview=True
                )
            except Exception as e:
                logger.warning(f"发送视频按钮消息失败: {e}")
        
        # 返回发送结果
        return message_sent

    async def _send_media_group_with_local_files(
        self,
        chat_id: str,
        message: str,
        escaped_message: str,
        media_list: List[Dict],
        filtered_photos: List[Dict],
        videos: List[Dict],
        reply_markup=None,
    ) -> bool:
        """调度媒体组下载与上传，保持原有排版"""
        if not self.media_manager:
            return False

        try:
            task = asyncio.create_task(
                self._process_media_group_and_upload(
                    chat_id=chat_id,
                    message=message,
                    escaped_message=escaped_message,
                    media_list=media_list,
                    filtered_photos=filtered_photos,
                    videos=videos,
                    reply_markup=reply_markup,
                )
            )
            self._track_background_task(task)
            logger.info("📦 媒体组已提交后台上传任务 (照片:%d, 视频:%d)", len(filtered_photos), len(videos))
            return True
        except Exception as err:
            logger.error(f"调度媒体组上传失败: {err}")
            return False

    async def _send_video_link_fallback(self, chat_id: str, media: Dict, escaped_caption: Optional[str]) -> bool:
        """将视频降级为带按钮的链接发送"""
        try:
            btn = self._create_video_buttons([
                {
                    'url': media['url'],
                    'duration_ms': media.get('duration_ms', 0)
                }
            ])

            caption_text = escaped_caption or html.escape("📺 观看视频")
            thumbnail = media.get('thumbnail')

            if thumbnail:
                await self._retry_on_network_error(
                    self.bot.send_photo,
                    chat_id=chat_id,
                    photo=thumbnail,
                    caption=caption_text,
                    parse_mode=ParseMode.HTML,
                    reply_markup=btn
                )
            else:
                await self._retry_on_network_error(
                    self.bot.send_message,
                    chat_id=chat_id,
                    text=caption_text,
                    parse_mode=ParseMode.HTML,
                    disable_web_page_preview=True,
                    reply_markup=btn
                )

            return True
        except Exception as fallback_error:
            logger.error(f"降级链接发送失败: {fallback_error}")
            return False

    async def _send_media_individually(self, chat_id: str, message: str, media_list: List[Dict], reply_markup=None):
        """单独发送每个媒体文件（保留原方法兼容性）"""
        return await self._send_media_individually_with_fallback(chat_id, message, media_list, reply_markup)

    async def _send_media_as_links_fallback(self, chat_id: str, message: str, media_list: List[Dict], reply_markup=None):
        """最终保底方案：将所有媒体转为链接发送，确保内容能够送达"""
        try:
            # 收集所有媒体链接（纯文本，不使用Markdown）
            media_links = []
            
            for media in media_list:
                if media['type'] in ['photo', 'video', 'animation', 'document']:
                    if media['type'] == 'photo':
                        media_links.append(f"🖼️ 查看图片 {media['url']}")
                    elif media['type'] == 'video':
                        duration_text = ""
                        if media.get('duration_ms'):
                            duration_s = media['duration_ms'] // 1000
                            minutes = duration_s // 60
                            seconds = duration_s % 60
                            duration_text = f" ({minutes:02d}:{seconds:02d})"
                        media_links.append(f"🎥 观看视频{duration_text} {media['url']}")
                    elif media['type'] == 'animation':
                        media_links.append(f"🎭 观看动图 {media['url']}")
                    elif media['type'] == 'document':
                        media_links.append(f"📎 下载文件 {media['url']}")
                elif media['type'] == 'video_link':
                    duration_text = ""
                    if media.get('duration_ms'):
                        duration_s = media['duration_ms'] // 1000
                        minutes = duration_s // 60
                        seconds = duration_s % 60
                        duration_text = f" ({minutes:02d}:{seconds:02d})"
                    media_links.append(f"🎥 观看视频{duration_text} {media['url']}")
            
            if media_links:
                # 构建包含媒体链接的消息（转为HTML安全文本）
                links_text = "\n".join(media_links)
                full_message = f"{message}\n\n📎 媒体链接：\n{links_text}"
                escaped_full = html.escape(full_message)
                
                await self._retry_on_network_error(
                    self.bot.send_message,
                    chat_id=chat_id,
                    text=escaped_full,
                    parse_mode=ParseMode.HTML,
                    disable_web_page_preview=True,
                    reply_markup=reply_markup
                )
                
                logger.info(f"使用保底方案发送媒体链接成功")
                return True
            else:
                logger.error(f"没有可用的媒体链接")
                return False
                
        except Exception as e:
            logger.error(f"保底方案发送失败: {e}")
            # 最后的最后，发送简化版本
            try:
                simple_message = f"{message}\n\n⚠️ 媒体文件暂时无法显示"
                await self._retry_on_network_error(
                    self.bot.send_message,
                    chat_id=chat_id,
                    text=html.escape(simple_message),
                    parse_mode=ParseMode.HTML,
                    disable_web_page_preview=True
                )
                logger.warning(f"使用简化保底方案发送成功")
                return True
            except Exception as e2:
                logger.error(f"简化保底方案也失败: {e2}")
                return False
    
    
    async def download_and_send_media(self, chat_id: str, message: str, media_list: List[Dict], temp_dir: str = None):
        """
        下载媒体文件后发送（用于处理需要下载的媒体）
        
        Args:
            chat_id: 群聊ID
            message: 消息文本
            media_list: 媒体列表
            temp_dir: 临时文件夹
        """
        if temp_dir is None:
            temp_dir = self.config.temp_dir
        temp_path = Path(temp_dir)
        temp_path.mkdir(exist_ok=True)
        
        downloaded_media = []
        
        try:
            for i, media in enumerate(media_list):
                if media['type'] in ['photo', 'video', 'animation']:
                    file_path = await self._download_media(media['url'], temp_path, f"media_{i}")
                    if file_path:
                        downloaded_media.append({
                            'type': media['type'],
                            'path': file_path,
                            'original': media
                        })
            
            # 发送下载的媒体
            await self._send_downloaded_media(chat_id, message, downloaded_media)
            
        finally:
            # 清理临时文件
            for media in downloaded_media:
                try:
                    media['path'].unlink()
                except Exception:
                    pass
    
    async def _download_media(self, url: str, temp_dir: Path, filename_prefix: str) -> Optional[Path]:
        """下载媒体文件"""
        # 确保session存在
        session_created = False
        if not self.session:
            self.session = aiohttp.ClientSession()
            session_created = True

        try:
            # 添加headers模拟浏览器请求，提高成功率
            headers = {
                'User-Agent': 'Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36',
                'Accept': 'image/webp,image/apng,image/*,*/*;q=0.8',
                'Accept-Language': 'en-US,en;q=0.9',
            }

            async with self.session.get(url, headers=headers, timeout=aiohttp.ClientTimeout(total=30)) as response:
                if response.status == 200:
                    # 从Content-Type或URL推断文件扩展名
                    content_type = response.headers.get('Content-Type', '')
                    if 'image' in content_type:
                        ext = '.jpg'
                    elif 'video' in content_type:
                        ext = '.mp4'
                    else:
                        ext = Path(url).suffix or '.tmp'

                    file_path = temp_dir / f"{filename_prefix}{ext}"

                    # 下载文件
                    async with aiofiles.open(file_path, 'wb') as f:
                        async for chunk in response.content.iter_chunked(8192):
                            await f.write(chunk)

                    logger.info(f"成功下载媒体: {file_path.name} ({file_path.stat().st_size / 1024:.1f}KB)")
                    return file_path
                else:
                    logger.warning(f"下载媒体失败，HTTP {response.status}: {url}")
        except Exception as e:
            logger.error(f"下载媒体失败 {url}: {e}")
        finally:
            # 如果是临时创建的session，关闭它
            if session_created and self.session:
                await self.session.close()
                self.session = None

        return None
    
    async def _send_downloaded_media(self, chat_id: str, message: str, downloaded_media: List[Dict]):
        """发送已下载的媒体文件"""
        if not downloaded_media:
            await self.bot.send_message(
                chat_id=chat_id,
                text=html.escape(message),
                parse_mode=ParseMode.HTML,
                disable_web_page_preview=True
            )
            return
        
        # 构建媒体组
        media_group = []
        
        for i, media in enumerate(downloaded_media[:self.MAX_MEDIA_GROUP_SIZE]):
            try:
                with open(media['path'], 'rb') as f:
                    if media['type'] == 'photo':
                        media_group.append(InputMediaPhoto(
                            media=f.read(),
                            caption=html.escape(message) if i == 0 else None,
                            parse_mode=ParseMode.HTML
                        ))
                    elif media['type'] == 'video':
                        media_group.append(InputMediaVideo(
                            media=f.read(),
                            caption=html.escape(message) if i == 0 else None,
                            parse_mode=ParseMode.HTML
                        ))
            except Exception as e:
                logger.warning(f"准备媒体文件失败: {e}")
        
        # 发送媒体组
        if media_group:
            try:
                await self._retry_on_network_error(
                    self.bot.send_media_group,
                    chat_id=chat_id,
                    media=media_group
                )
            except Exception as e:
                logger.error(f"发送下载的媒体组失败: {e}")
    
    async def send_notification(self, chat_id: str, message: str) -> bool:
        """发送通知消息"""
        try:
            # 首先清理Markdown格式
            cleaned_message = self._clean_markdown_message(message)
            
            # 尝试使用Markdown解析
            await self._retry_on_network_error(
                self.bot.send_message,
                chat_id=chat_id,
                text=cleaned_message,
                parse_mode=ParseMode.MARKDOWN,
                disable_web_page_preview=True
            )
            return True
        except Exception as e:
            logger.warning(f"Markdown解析失败: {e}")
            try:
                # 如果Markdown解析失败，移除所有格式标记后重试
                plain_message = re.sub(r'[*_`\[\]()]', '', message)
                await self._retry_on_network_error(
                    self.bot.send_message,
                    chat_id=chat_id,
                    text=plain_message,
                    parse_mode=None,
                    disable_web_page_preview=True
                )
                logger.info("已使用纯文本模式发送通知")
                return True
            except Exception as e2:
                logger.error(f"发送通知失败: {e2}")
                return False
    
    async def test_connection(self) -> bool:
        """测试Bot连接"""
        try:
            await self._retry_on_network_error(self.bot.get_me)
            return True
        except Exception as e:
            logger.error(f"Bot连接测试失败: {e}")
            return False

    async def _send_video_with_smart_download(
        self,
        chat_id: str,
        media: Dict,
        escaped_caption: Optional[str] = None,
        reply_markup=None
    ) -> bool:
        """调度智能下载任务并异步上传大视频"""

        if not self.media_manager:
            logger.warning("媒体处理器未启用")
            return False

        video_url = media.get('url')
        if not video_url:
            logger.error("智能下载任务缺少视频URL")
            return False

        task = asyncio.create_task(
            self._process_and_upload_video(
                chat_id=chat_id,
                video_url=video_url,
                escaped_caption=escaped_caption,
                thumbnail_url=media.get('thumbnail'),
                media=media,
                reply_markup=reply_markup,
            )
        )
        self._track_background_task(task)
        return True

    async def _process_and_upload_video(
        self,
        chat_id: str,
        video_url: str,
        escaped_caption: Optional[str],
        thumbnail_url: Optional[str],
        media: Dict,
        reply_markup=None,
    ) -> bool:
        logger.info("📥 提交媒体处理任务: %s", video_url)
        enable_compression = not self.config.use_local_bot_api
        cleanup_paths = set()

        try:
            result = await self.media_manager.submit(
                video_url=video_url,
                thumbnail_url=thumbnail_url,
                max_video_size=self.MAX_VIDEO_SIZE,
                enable_compression=enable_compression,
            )

            if not result.success or not result.data:
                logger.error(f"媒体处理失败: {result.error}")
                await self._send_video_link_fallback(chat_id, media, escaped_caption)
                return False

            prepared = result.data
            cleanup_paths.update(prepared.cleanup_files)
            logger.info("✅ 媒体处理完成，准备上传: %s", prepared.video_path)

            success = await self._upload_prepared_video(
                chat_id=chat_id,
                prepared=prepared,
                escaped_caption=escaped_caption,
                reply_markup=reply_markup,
            )

            if success:
                return True

            await self._send_video_link_fallback(chat_id, media, escaped_caption)
            return False

        except Exception as e:
            logger.error(f"智能视频发送失败: {e}")
            try:
                await self._send_video_link_fallback(chat_id, media, escaped_caption)
            except Exception as fallback_err:
                logger.error(f"视频链接回退发送失败: {fallback_err}")
            return False

        finally:
            if self.config.auto_cleanup_downloads:
                for path in cleanup_paths:
                    if path and Path(path).exists():
                        try:
                            Path(path).unlink()
                            logger.debug(f"已清理临时视频文件: {Path(path).name}")
                        except Exception as cleanup_err:
                            logger.warning(f"清理临时文件失败: {cleanup_err}")

    async def _process_media_group_and_upload(
        self,
        chat_id: str,
        message: str,
        escaped_message: str,
        media_list: List[Dict],
        filtered_photos: List[Dict],
        videos: List[Dict],
        reply_markup=None,
    ) -> bool:
        enable_compression = not self.config.use_local_bot_api
        cleanup_paths: Set[Path] = set()
        prepared_videos: List[PreparedVideo] = []

        try:
            video_slots = max(0, self.MAX_MEDIA_GROUP_SIZE - len(filtered_photos))
            for video in videos[:video_slots]:
                result = await self.media_manager.submit(
                    video_url=video['url'],
                    thumbnail_url=video.get('thumbnail'),
                    max_video_size=self.MAX_VIDEO_SIZE,
                    enable_compression=enable_compression,
                )
                if not result.success or not result.data:
                    raise RuntimeError(result.error or "未知错误")
                prepared_videos.append(result.data)
                cleanup_paths.update(result.data.cleanup_files)
                logger.info("✅ 媒体组视频处理完成: %s", result.data.video_path)

            success = await self._upload_media_group(
                chat_id=chat_id,
                escaped_message=escaped_message,
                filtered_photos=filtered_photos,
                prepared_videos=prepared_videos,
                reply_markup=reply_markup,
            )

            if success:
                return True

            raise RuntimeError("上传媒体组失败")

        except Exception as group_error:
            logger.error(f"本地媒体组发送失败: {group_error}")
            try:
                success = await self._send_media_individually_with_fallback(chat_id, message, media_list, reply_markup)
                if success:
                    logger.info("✅ 媒体组回退为逐条发送成功")
                    return True
            except Exception as individual_err:
                logger.error(f"媒体组回退到单条发送失败: {individual_err}")

            try:
                success_links = await self._send_media_as_links_fallback(chat_id, message, media_list, reply_markup)
                if success_links:
                    logger.info("✅ 媒体组回退为链接发送成功")
                    return True
            except Exception as links_err:
                logger.error(f"媒体组回退为链接失败: {links_err}")

            return False

        finally:
            if self.config.auto_cleanup_downloads:
                for path in cleanup_paths:
                    if path and Path(path).exists():
                        try:
                            Path(path).unlink()
                            logger.debug(f"已清理媒体组临时文件: {Path(path).name}")
                        except Exception as cleanup_err:
                            logger.warning(f"清理媒体组临时文件失败: {cleanup_err}")

    async def _upload_media_group(
        self,
        chat_id: str,
        escaped_message: str,
        filtered_photos: List[Dict],
        prepared_videos: List[PreparedVideo],
        reply_markup=None,
    ) -> bool:
        async with self._upload_semaphore:
            await self._throttle_chat(chat_id)

            with ExitStack() as stack:
                media_group = []
                caption_assigned = False

                for photo in filtered_photos[:self.MAX_MEDIA_GROUP_SIZE]:
                    try:
                        caption = escaped_message if not caption_assigned else None
                        if photo.get('type') == 'document':
                            media_group.append(
                                InputMediaDocument(
                                    media=photo['url'],
                                    caption=caption,
                                    parse_mode=ParseMode.HTML
                                )
                            )
                        else:
                            media_group.append(
                                InputMediaPhoto(
                                    media=photo['url'],
                                    caption=caption,
                                    parse_mode=ParseMode.HTML
                                )
                            )
                        if caption and not caption_assigned:
                            caption_assigned = True
                    except Exception as photo_err:
                        logger.warning(f"媒体组添加图片失败: {photo_err}")

                remaining_slots = self.MAX_MEDIA_GROUP_SIZE - len(media_group)

                for prepared in prepared_videos[:remaining_slots]:
                    video_file = stack.enter_context(open(prepared.video_path, 'rb'))
                    thumbnail_file = None
                    if prepared.thumbnail_path and Path(prepared.thumbnail_path).exists():
                        thumbnail_file = stack.enter_context(open(prepared.thumbnail_path, 'rb'))
                        if not getattr(thumbnail_file, 'name', None):
                            thumbnail_file.name = Path(prepared.thumbnail_path).name

                    caption = escaped_message if not caption_assigned else None

                    if prepared.send_as_document:
                        media_group.append(
                            InputMediaDocument(
                                media=video_file,
                                caption=caption,
                                parse_mode=ParseMode.HTML
                            )
                        )
                    else:
                        media_group.append(
                            InputMediaVideo(
                                media=video_file,
                                caption=caption,
                                parse_mode=ParseMode.HTML,
                                duration=prepared.duration,
                                width=prepared.width,
                                height=prepared.height,
                                supports_streaming=True,
                                thumbnail=thumbnail_file
                            )
                        )

                    if caption and not caption_assigned:
                        caption_assigned = True

                if not media_group:
                    raise RuntimeError("媒体组为空")

                await self._retry_on_network_error(
                    self.bot.send_media_group,
                    chat_id=chat_id,
                    media=media_group,
                    read_timeout=self.request_timeout,
                    write_timeout=self.request_timeout
                )

            if reply_markup:
                await self._retry_on_network_error(
                    self.bot.send_message,
                    chat_id=chat_id,
                    text=escaped_message,
                    reply_markup=reply_markup,
                    parse_mode=ParseMode.HTML,
                    disable_web_page_preview=True
                )

            logger.info("✅ 媒体组发送成功（本地上传）")
            return True

    async def _upload_prepared_video(
        self,
        chat_id: str,
        prepared: PreparedVideo,
        escaped_caption: Optional[str],
        reply_markup=None,
    ) -> bool:
        async with self._upload_semaphore:
            async def send_video():
                await self._throttle_chat(chat_id)
                with ExitStack() as stack:
                    video_file = stack.enter_context(open(prepared.video_path, 'rb'))
                    thumbnail_file = None
                    if prepared.thumbnail_path and Path(prepared.thumbnail_path).exists():
                        thumbnail_file = stack.enter_context(open(prepared.thumbnail_path, 'rb'))
                        if not getattr(thumbnail_file, 'name', None):
                            thumbnail_file.name = Path(prepared.thumbnail_path).name
                    await self._retry_on_network_error(
                        self.bot.send_video,
                        chat_id=chat_id,
                        video=video_file,
                        caption=escaped_caption,
                        parse_mode=ParseMode.HTML,
                        duration=prepared.duration,
                        width=prepared.width,
                        height=prepared.height,
                        supports_streaming=True,
                        thumbnail=thumbnail_file,
                        reply_markup=reply_markup,
                        read_timeout=self.request_timeout,
                        write_timeout=self.request_timeout,
                    )

            async def send_document():
                await self._throttle_chat(chat_id)
                with ExitStack() as stack:
                    video_file = stack.enter_context(open(prepared.video_path, 'rb'))
                    thumbnail_file = None
                    if prepared.thumbnail_path and Path(prepared.thumbnail_path).exists():
                        thumbnail_file = stack.enter_context(open(prepared.thumbnail_path, 'rb'))
                        if not getattr(thumbnail_file, 'name', None):
                            thumbnail_file.name = Path(prepared.thumbnail_path).name
                    await self._retry_on_network_error(
                        self.bot.send_document,
                        chat_id=chat_id,
                        document=video_file,
                        caption=escaped_caption,
                        parse_mode=ParseMode.HTML,
                        thumbnail=thumbnail_file,
                        reply_markup=reply_markup,
                        read_timeout=self.request_timeout,
                        write_timeout=self.request_timeout,
                    )

            try:
                if prepared.send_as_document:
                    await send_document()
                    logger.info("✅ 视频发送成功（文档模式回退）")
                    return True

                try:
                    await send_video()
                    logger.info("✅ 视频发送成功（智能下载模式）")
                    return True
                except Exception as send_error:
                    error_text = str(send_error).lower()
                    if "request entity too large" in error_text or "file is too big" in error_text or prepared.send_as_document:
                        logger.warning("send_video 返回文件过大，改用 send_document 方式上传")
                        await send_document()
                        logger.info("✅ 视频发送成功（文档模式回退）")
                        return True
                    raise

            except Exception as e:
                logger.error(f"本地视频上传失败: {e}")
                return False

    async def flush_pending_uploads(self):
        if not self._pending_upload_tasks:
            logger.debug("无后台上传任务待处理")
            return
        tasks = list(self._pending_upload_tasks)
        logger.info("等待后台上传任务完成，总计: %d", len(tasks))
        await asyncio.gather(*tasks, return_exceptions=True)
        for task in tasks:
            self._pending_upload_tasks.discard(task)
        logger.info("后台上传任务已全部完成")

    async def shutdown(self):
        """关闭媒体处理相关资源"""
        await self.flush_pending_uploads()
        if self.media_manager:
            await self.media_manager.stop()
        if self.session:
            await self.session.close()
            self.session = None
