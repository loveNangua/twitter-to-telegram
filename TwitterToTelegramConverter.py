import json
import re
import sys
import argparse
import aiohttp
import logging
from typing import List, Dict, Optional, Union
from pathlib import Path

logger = logging.getLogger(__name__)


class TwitterToTelegramConverter:
    """
    Twitter JSON 到 Telegram 消息的转换器
    """

    def __init__(self, max_video_size_mb: int = 50):
        self.max_video_size_mb = max_video_size_mb
        self.max_video_size_bytes = max_video_size_mb * 1024 * 1024

    def convert(self, json_input: Union[str, Dict, List]) -> List[Dict]:
        """
        转换JSON输入为Telegram消息格式

        Args:
            json_input: 可以是JSON字符串、字典对象或文件路径

        Returns:
            转换后的消息列表，每个元素包含message和media
        """
        # 1. 解析输入
        data = self._parse_input(json_input)

        # 2. 提取推文列表
        tweets = self._extract_tweets(data)

        # 3. 转换每条推文
        results = []
        for tweet in tweets:
            result = self._convert_tweet(tweet)
            if result:
                results.append(result)

        return results

    async def convert_async(self, json_input: Union[str, Dict, List]) -> List[Dict]:
        """
        异步版本：转换JSON输入为Telegram消息格式（适用于已运行的事件循环环境，如Bot内部）

        Args:
            json_input: 可以是JSON字符串、字典对象或文件路径

        Returns:
            转换后的消息列表，每个元素包含message和media
        """
        # 1. 解析输入
        data = self._parse_input(json_input)

        # 2. 提取推文列表
        tweets = self._extract_tweets(data)

        # 3. 转换每条推文（异步媒体校验）
        results = []
        for tweet in tweets:
            parsed = self._parse_tweet(tweet)
            message = self._format_telegram_message(parsed)
            media = await self._validate_and_extract_media(parsed)
            results.append({
                'message': message,
                'media': media,
                'parsed_data': parsed
            })

        return results

    def _parse_input(self, json_input: Union[str, Dict, List]) -> Union[Dict, List]:
        """解析各种格式的输入"""
        if isinstance(json_input, (dict, list)):
            return json_input

        if isinstance(json_input, str):
            # 检查是否是文件路径
            if json_input.strip().startswith('{') or json_input.strip().startswith('['):
                # 这是JSON字符串
                return json.loads(json_input)
            else:
                # 可能是文件路径
                path = Path(json_input)
                if path.exists():
                    with open(path, 'r', encoding='utf-8') as f:
                        return json.load(f)
                else:
                    # 尝试作为JSON字符串解析
                    return json.loads(json_input)

        raise ValueError("无法解析输入数据")

    def _extract_tweets(self, data: Union[Dict, List]) -> List[Dict]:
        """从数据中提取推文列表"""
        tweets = []

        if isinstance(data, dict):
            if 'data' in data and isinstance(data['data'], list):
                tweets = data['data']
            else:
                tweets = [data]
        elif isinstance(data, list):
            tweets = data

        return tweets

    def _convert_tweet(self, tweet: Dict) -> Optional[Dict]:
        """转换单条推文"""
        try:
            # 解析推文数据
            parsed = self._parse_tweet(tweet)

            # 生成Telegram消息
            message = self._format_telegram_message(parsed)

            # 生成媒体列表
            media = self._extract_media(parsed)

            return {
                'message': message,
                'media': media,
                'parsed_data': parsed
            }
        except Exception as e:
            print(f"转换推文时出错: {e}")
            return None

    def _parse_tweet(self, tweet: Dict) -> Dict:
        """解析推文数据"""
        result = {
            'id': tweet.get('id'),
            'username': None,
            'retweeter': None,
            'content': None,
            'tags': [],
            'media': {'images': [], 'videos': [], 'gifs': []},
            'is_retweet': False,
            'is_reply': False,
            'quoted_tweet': None
        }

        # 标记是否来自 conversation（用于媒体筛选）
        result['from_conversation'] = bool(tweet.get('_from_conversation'))

        # 处理转推
        if 'retweetedStatus' in tweet:
            result['is_retweet'] = True
            result['username'] = tweet['retweetedStatus'].get('user', {}).get('screenName', 'Unknown')
            result['retweeter'] = tweet.get('user', {}).get('screenName', 'Unknown')
            content_tweet = tweet['retweetedStatus']
        else:
            result['username'] = tweet.get('user', {}).get('screenName', 'Unknown')
            content_tweet = tweet

        # 处理回复
        if tweet.get('inReplyToStatusId'):
            result['is_reply'] = True

        # 处理引用推文
        if 'quotedStatus' in tweet:
            result['quoted_tweet'] = {
                'username': tweet['quotedStatus'].get('user', {}).get('screenName', 'Unknown'),
                'text': tweet['quotedStatus'].get('text', '')
            }

        # 提取内容
        result['content'] = content_tweet.get('text', '')

        # 提取标签
        result['tags'] = re.findall(r'#\w+', result['content'])

        # 解析媒体
        # 一些数据源会把扩展视频放在 ext_tw_video_* 路径下，仍然是 type=video
        for media in content_tweet.get('mediaEntities', []):
            media_type = media.get('type')

            if media_type == 'photo':
                result['media']['images'].append({
                    'url': media.get('mediaURL')
                })
            elif media_type == 'video':
                video_info = self._parse_video(media)
                if video_info:
                    result['media']['videos'].append(video_info)
            elif media_type == 'animated_gif':
                gif_info = self._parse_gif(media)
                if gif_info:
                    result['media']['gifs'].append(gif_info)

        # 生成原文链接：优先原推链接
        if result['id']:
            original_user = result['username']
            original_id = result['id']
            if 'retweetedStatus' in tweet:
                original_user = tweet['retweetedStatus'].get('user', {}).get('screenName', original_user)
                original_id = tweet['retweetedStatus'].get('id', original_id)
            result['url'] = f"https://twitter.com/{original_user}/status/{original_id}"

        return result

    async def _get_media_info(self, url: str) -> Dict:
        """获取媒体文件的真实信息"""
        try:
            async with aiohttp.ClientSession() as session:
                async with session.head(url, timeout=aiohttp.ClientTimeout(total=10)) as response:
                    if response.status == 200:
                        content_length = response.headers.get('Content-Length')
                        content_type = response.headers.get('Content-Type', '')
                        
                        return {
                            'size': int(content_length) if content_length else 0,
                            'content_type': content_type,
                            'valid': True
                        }
        except Exception as e:
            logger.warning(f"获取媒体信息失败 {url}: {e}")
        
        return {'size': 0, 'content_type': '', 'valid': False}
    
    def _construct_weserv_url(self, url: str, width: int = None, height: int = None, 
                             output_format: str = None, quality: int = None) -> str:
        """构建 Weserv 图片处理 URL（参考 RSS Bot）"""
        base_url = "https://images.weserv.nl/"
        params = []
        
        # URL 编码
        import urllib.parse
        encoded_url = urllib.parse.quote(url, safe='')
        params.append(f"url={encoded_url}")
        
        if width:
            params.append(f"w={width}")
        if height:
            params.append(f"h={height}")
        if output_format:
            params.append(f"output={output_format}")
        if quality:
            params.append(f"q={quality}")
            
        # 防止放大
        params.append("we=1")
        
        return base_url + "?" + "&".join(params)
    
    def _convert_image_format(self, url: str, content_type: str) -> Dict:
        """智能图片格式转换（参考 RSS Bot）"""
        result = {
            'url': url,
            'converted': False,
            'reason': ''
        }
        
        if not content_type:
            return result
            
        content_type_lower = content_type.lower()
        
        # 需要转换的格式
        if any(keyword in content_type_lower for keyword in ['webp', 'svg', 'application']):
            # 使用 Weserv 转换为 JPG
            converted_url = self._construct_weserv_url(
                url,
                width=2560,
                height=2560,
                output_format='jpg',
                quality=89
            )
            result['url'] = converted_url
            result['converted'] = True
            result['reason'] = f'转换 {content_type} 为 JPG 格式'
            logger.info(f"图片格式转换: {content_type} -> JPG")
        
        return result
    
    async def _process_video_with_fallback(self, video: Dict) -> Optional[Dict]:
        """智能视频处理，参考 RSS Bot 的回退机制"""
        original_url = video['url']
        thumbnail = video.get('thumbnail')
        duration_ms = video.get('duration_ms', 0)
        bitrate = video.get('bitrate', 0)
        
        # 第一步：尝试获取真实视频信息
        if video.get('needs_validation', False):
            media_info = await self._get_media_info(original_url)
            real_size = media_info['size'] if media_info['valid'] else video.get('size_bytes', 0)
        else:
            real_size = video.get('size_bytes', 0)
        
        # 第二步：视频大小验证（参考 RSS Bot 的 maxSize 检查）
        size_limit = self.max_video_size_bytes or (50 * 1024 * 1024)

        if real_size > size_limit:
            limit_mb = size_limit / (1024 * 1024)
            logger.info(
                f"视频过大 ({real_size/1024/1024:.1f}MB > {limit_mb:.1f}MB)，标记为智能下载"
            )
            return {
                'type': 'video',
                'url': original_url,
                'thumbnail': thumbnail,
                'duration_ms': duration_ms,
                'bitrate': bitrate,
                'real_size': real_size,
                'requires_download': True,
                'fallback_reason': '视频超过配置大小限制，需要智能下载'
            }
        
        # 第四步：检查视频格式和编码（参考 RSS Bot 的内容验证）
        if video.get('needs_validation', False):
            media_info = await self._get_media_info(original_url)
            if media_info['valid']:
                content_type = media_info.get('content_type', '').lower()
                if not self._is_supported_video_format(content_type):
                    logger.warning(f"不支持的视频格式: {content_type}")
                    return await self._video_fallback_to_thumbnail(original_url, thumbnail, duration_ms, bitrate, real_size)
        
        # 第五步：视频可以直接发送
        logger.info(f"视频验证通过 ({real_size/1024/1024:.1f}MB)，直接发送")
        return {
            'type': 'video',
            'url': original_url,
            'thumbnail': thumbnail,
            'duration_ms': duration_ms,
            'bitrate': bitrate,
            'real_size': real_size,
            'validation_passed': True
        }
    
    def _is_supported_video_format(self, content_type: str) -> bool:
        """检查是否为支持的视频格式"""
        if not content_type:
            return True  # 无法确定时假设支持
        
        supported_formats = [
            'video/mp4', 'video/mpeg4', 'video/h264',
            'video/x-msvideo',  # AVI
            'video/quicktime',  # MOV
        ]
        
        return any(fmt in content_type for fmt in supported_formats)
    
    async def _video_fallback_to_thumbnail(self, video_url: str, thumbnail: str, 
                                         duration_ms: int, bitrate: int, real_size: int) -> Dict:
        """视频回退到缩略图模式（参考 RSS Bot 的 typeFallbackTo = Image）"""
        
        # 优先使用视频自带的缩略图
        if thumbnail:
            # 验证缩略图是否可用
            thumbnail_info = await self._get_media_info(thumbnail)
            if thumbnail_info['valid']:
                logger.info(f"视频回退到缩略图模式，缩略图大小: {thumbnail_info['size']/1024:.1f}KB")
                
                # 检查缩略图是否也需要格式转换
                conversion_result = self._convert_image_format(thumbnail, thumbnail_info['content_type'])
                thumbnail_url = conversion_result['url'] if conversion_result['converted'] else thumbnail
                
                return {
                    'type': 'video_link',
                    'url': video_url,
                    'thumbnail': thumbnail_url,
                    'thumbnail_size': thumbnail_info['size'],
                    'size_mb': real_size / (1024 * 1024),
                    'duration_ms': duration_ms,
                    'bitrate': bitrate,
                    'fallback_reason': '视频过大，使用缩略图+链接模式',
                    'thumbnail_converted': conversion_result.get('converted', False)
                }
        
        # 如果没有缩略图，创建纯链接模式
        logger.warning(f"视频无缩略图，使用纯链接模式")
        return {
            'type': 'video_link',
            'url': video_url,
            'thumbnail': None,
            'size_mb': real_size / (1024 * 1024),
            'duration_ms': duration_ms,
            'bitrate': bitrate,
            'fallback_reason': '视频过大且无缩略图，使用纯链接模式'
        }

    def _parse_video(self, media: Dict) -> Optional[Dict]:
        """解析视频信息"""
        if 'videoInfo' not in media:
            return None

        variants = media['videoInfo'].get('variants', [])
        # 优先选带 bitrate 的 mp4，其次兜底选择任意 mp4
        mp4_variants = [v for v in variants if v.get('type') == 'video/mp4' and 'bitrate' in v]
        if not mp4_variants:
            mp4_variants = [v for v in variants if v.get('type') == 'video/mp4']

        if not mp4_variants:
            return None

        # 若无 bitrate 字段，则选择最后一个/分辨率较高的
        try:
            best = max(mp4_variants, key=lambda v: v.get('bitrate', 0))
        except ValueError:
            return None

        # 估算大小（保留原有逻辑作为后备）
        duration_ms = media['videoInfo'].get('duration', 0)
        bitrate = best.get('bitrate', 0)
        estimated_size = (bitrate * duration_ms) / (8 * 1000) if bitrate else 0

        return {
            'url': best['url'],
            'thumbnail': media.get('mediaURL'),
            'bitrate': bitrate,
            'duration_ms': duration_ms,
            'size_bytes': estimated_size,
            'is_large': estimated_size > self.max_video_size_bytes,
            'needs_validation': True  # 标记需要进一步验证
        }

    def _parse_gif(self, media: Dict) -> Optional[Dict]:
        """解析GIF信息"""
        if 'videoInfo' not in media:
            return None

        variants = media['videoInfo'].get('variants', [])
        mp4_variant = next((v for v in variants if v.get('type') == 'video/mp4'), None)

        if not mp4_variant:
            return None

        return {
            'url': mp4_variant['url'],
            'thumbnail': media.get('mediaURL')
        }

    def _clean_markdown_chars(self, text: str) -> str:
        """清理 Markdown 特殊字符，防止解析错误（用空格替换保持分隔）"""
        if not text:
            return text
        
        # 需要清理的 Markdown 特殊字符
        # 保留一些常用字符如 # @ . ! ? : ; - 
        
        # 这些字符通常起分隔作用，用空格替换
        separator_chars = ['(', ')', '[', ']', '{', '}', '|']
        
        # 这些字符直接移除
        remove_chars = ['*', '~', '`', '>', '+', '=']
        
        # 用空格替换分隔符字符
        for char in separator_chars:
            text = text.replace(char, ' ')
        
        # 直接移除格式字符
        for char in remove_chars:
            text = text.replace(char, '')
        
        # 处理连续的空格，但保持段落结构
        lines = text.split('\n')
        cleaned_lines = []
        for line in lines:
            # 每行内部的连续空格变成单个空格
            cleaned_line = ' '.join(line.split())
            if cleaned_line:  # 只保留非空行
                cleaned_lines.append(cleaned_line)
        
        return '\n'.join(cleaned_lines)
    
    def _format_telegram_message(self, parsed: Dict) -> str:
        """格式化为Telegram消息"""
        parts = []

        # 1. 用户名（使用 #用户名 格式）
        # 获取用户名，优先使用 parsed['username']，否则从 user 字段获取
        username = parsed.get('username')
        if not username and 'user' in parsed and isinstance(parsed['user'], dict):
            username = parsed['user'].get('screenName')
        
        display_name = self._clean_markdown_chars(username) if username else 'Unknown'
        
        # 如果是转推，格式：#转推者 #原作者
        if parsed['is_retweet'] and parsed.get('retweeter'):
            retweeter = self._clean_markdown_chars(parsed['retweeter'])
            first_line = f"#{retweeter} #{display_name}"
        else:
            first_line = f"#{display_name}"
        
        if parsed['is_reply']:
            first_line += " 💬"
        parts.append(first_line)

        # 2. 内容（清理特殊字符和标签）
        if parsed['content']:
            # 清理一些Twitter特有的链接
            content = re.sub(r'https://t\.co/\w+', '', parsed['content']).strip()
            
            # 移除内容中的标签（hashtag），因为后面会单独显示
            # 支持中文、英文、数字的标签，用空格替换保持分隔
            content = re.sub(r'#[\w\u4e00-\u9fff]+', ' ', content)
            
            # 清理多余的空格
            content = ' '.join(content.split()).strip()
            
            if content:
                # 清理 Markdown 特殊字符
                cleaned_content = self._clean_markdown_chars(content)
                parts.append(f"\n\n{cleaned_content}")

        # 3. 引用的推文
        if parsed['quoted_tweet']:
            quoted_username = self._clean_markdown_chars(parsed['quoted_tweet']['username'])
            parts.append(f"\n\n💭 引用 @{quoted_username}:")
            quoted_text = parsed['quoted_tweet']['text'][:100]
            if len(parsed['quoted_tweet']['text']) > 100:
                quoted_text += "..."
            cleaned_quoted_text = self._clean_markdown_chars(quoted_text)
            parts.append(f"\n{cleaned_quoted_text}")

        # 4. 标签（清理特殊字符）
        if parsed['tags']:
            cleaned_tags = [self._clean_markdown_chars(tag) for tag in parsed['tags']]
            parts.append(f"\n\n🏷 {' '.join(cleaned_tags)}")

        # 5. 媒体统计 - 移除媒体统计显示
        # 不再显示媒体统计信息

        # 6. 原文链接
        if parsed.get('url'):
            parts.append(f"\n\n🔗 {parsed['url']}")

        return ''.join(parts)

    async def _validate_and_extract_media(self, parsed: Dict) -> List[Dict]:
        """验证并提取媒体信息供Telegram使用"""
        media_list = []
        only_videos = parsed.get('from_conversation', False)

        # 图片 - 添加验证和格式转换
        if not only_videos:
            for img in parsed['media']['images']:
                original_url = img['url']
                media_item = {
                    'type': 'photo',
                    'url': original_url,
                    'original_type': 'photo'
                }
                
                # 获取真实媒体信息
                media_info = await self._get_media_info(original_url)
                if media_info['valid']:
                    # 首先尝试格式转换（参考 RSS Bot）
                    conversion_result = self._convert_image_format(original_url, media_info['content_type'])
                    if conversion_result['converted']:
                        media_item['url'] = conversion_result['url']
                        media_item['conversion_info'] = conversion_result['reason']
                        logger.info(f"图片格式转换: {conversion_result['reason']}")
                    
                    # 检查大小限制 - Telegram 图片限制：5MB
                    if media_info['size'] > 5 * 1024 * 1024:
                        logger.warning(f"图片过大 ({media_info['size']/1024/1024:.1f}MB)，标记为文档发送")
                        media_item['type'] = 'document'
                        media_item['size_bytes'] = media_info['size']
                        # 如果转换了格式，恢复原URL用于文档发送
                        if conversion_result['converted']:
                            media_item['url'] = original_url
                    
                    # 检查是否是完全不支持的格式（转换后仍然不支持的）
                    content_type = media_info['content_type'].lower()
                    if (not conversion_result['converted'] and content_type and 
                        not any(t in content_type for t in ['jpeg', 'jpg', 'png', 'gif', 'webp'])):
                        logger.warning(f"不支持的图片格式: {content_type}，标记为文档发送")
                        media_item['type'] = 'document'
                        media_item['size_bytes'] = media_info['size']
                
                media_list.append(media_item)

        # GIF - 保持原有逻辑
        if not only_videos:
            for gif in parsed['media']['gifs']:
                media_list.append({
                    'type': 'animation',
                    'url': gif['url'],
                    'thumbnail': gif['thumbnail']
                })

        # 视频 - 参考 RSS Bot 的智能处理逻辑
        for video in parsed['media']['videos']:
            video_item = await self._process_video_with_fallback(video)
            if video_item:
                media_list.append(video_item)

        return media_list
    
    def _extract_media(self, parsed: Dict) -> List[Dict]:
        """提取媒体信息供Telegram使用（同步环境使用）。
        注意：在异步环境（如Telegram Bot运行中）请使用 convert_async。
        """
        import asyncio
        try:
            loop = asyncio.get_event_loop()
            if loop.is_running():
                # 在运行中的事件循环内无法运行阻塞调用
                # 返回简化版本，避免异步调用
                return self._extract_media_sync(parsed)
        except RuntimeError:
            # 无事件循环时创建新的
            loop = asyncio.new_event_loop()
            asyncio.set_event_loop(loop)
            try:
                result = loop.run_until_complete(self._validate_and_extract_media(parsed))
                return result
            finally:
                loop.close()
                asyncio.set_event_loop(None)

        return loop.run_until_complete(self._validate_and_extract_media(parsed))
    
    def _extract_media_sync(self, parsed: Dict) -> List[Dict]:
        """同步版本的媒体提取，避免事件循环冲突"""
        media_list = []
        only_videos = parsed.get('from_conversation', False)
        
        # 图片 - 简化处理，避免异步调用
        if not only_videos:
            for img in parsed['media']['images']:
                media_list.append({
                    'type': 'photo',
                    'url': img['url'],
                    'original_type': 'photo'
                })
        
        # GIF
        if not only_videos:
            for gif in parsed['media']['gifs']:
                media_list.append({
                    'type': 'animation',
                    'url': gif['url'],
                    'thumbnail': gif.get('thumbnail')
                })
        
        # 视频 - 简化处理，根据预估大小判断
        for video in parsed['media']['videos']:
            if video.get('is_large'):
                media_list.append({
                    'type': 'video_link',
                    'url': video['url'],
                    'thumbnail': video.get('thumbnail'),
                    'duration_ms': video.get('duration_ms', 0),
                    'bitrate': video.get('bitrate', 0)
                })
            else:
                media_list.append({
                    'type': 'video',
                    'url': video['url'],
                    'thumbnail': video.get('thumbnail')
                })
        
        return media_list

    def convert_to_text(self, json_input: Union[str, Dict, List]) -> str:
        """转换为纯文本输出（用于调试或查看）"""
        results = self.convert(json_input)
        output = []

        for i, result in enumerate(results):
            output.append(f"{'=' * 60}")
            output.append(f"推文 #{i + 1}")
            output.append(f"{'=' * 60}")
            output.append(result['message'])

            if result['media']:
                output.append(f"\n媒体文件:")
                for j, media in enumerate(result['media']):
                    output.append(f"  {j + 1}. {media['type']}: {media['url'][:50]}...")

            output.append("")

        return '\n'.join(output)


# 命令行工具
def main():
    parser = argparse.ArgumentParser(description='Twitter JSON to Telegram 转换器')
    parser.add_argument('input', help='JSON文件路径或JSON字符串')
    parser.add_argument('-o', '--output', help='输出文件路径（默认输出到控制台）')
    parser.add_argument('-f', '--format', choices=['json', 'text'], default='text',
                        help='输出格式（默认: text）')
    parser.add_argument('--max-video-size', type=int, default=50,
                        help='视频大小限制（MB，默认: 50）')

    args = parser.parse_args()

    # 创建转换器
    converter = TwitterToTelegramConverter(max_video_size_mb=args.max_video_size)

    try:
        if args.format == 'json':
            # JSON格式输出
            results = converter.convert(args.input)
            output = json.dumps(results, ensure_ascii=False, indent=2)
        else:
            # 文本格式输出
            output = converter.convert_to_text(args.input)

        # 输出结果
        if args.output:
            with open(args.output, 'w', encoding='utf-8') as f:
                f.write(output)
            print(f"转换完成！结果已保存到: {args.output}")
        else:
            print(output)

    except Exception as e:
        print(f"错误: {e}", file=sys.stderr)
        sys.exit(1)


# 简单的使用示例
def simple_example():
    # 创建转换器
    converter = TwitterToTelegramConverter()

    # 示例1: 从文件转换
    print("=== 从文件转换 ===")
    results = converter.convert('example.json')
    for result in results:
        print(result['message'])
        print()

    # 示例2: 从JSON字符串转换
    print("\n=== 从JSON字符串转换 ===")
    json_str = '''
    {
        "id": "123456",
        "text": "Hello World! #test",
        "user": {"screenName": "testuser"},
        "mediaEntities": []
    }
    '''
    text_output = converter.convert_to_text(json_str)
    print(text_output)

    # 示例3: 从字典对象转换
    print("\n=== 从字典对象转换 ===")
    tweet_dict = {
        "id": "789",
        "text": "Check out this video!",
        "user": {"screenName": "videouser"},
        "mediaEntities": [{
            "type": "video",
            "mediaURL": "https://example.com/thumb.jpg",
            "videoInfo": {
                "duration": 30000,
                "variants": [
                    {"type": "video/mp4", "bitrate": 1000000, "url": "https://example.com/video.mp4"}
                ]
            }
        }]
    }
    results = converter.convert(tweet_dict)
    print(results[0]['message'])


if __name__ == "__main__":
    # 如果有命令行参数，运行命令行工具
    if len(sys.argv) > 1:
        main()
    else:
        # 否则运行示例
        simple_example()
