import asyncio
import json
import logging
import random
import time
import aiohttp
from typing import Dict, List, Optional, Set
from datetime import datetime, timedelta
from pathlib import Path

from subscription_manager import SubscriptionManager
from bot_config import BotConfig

logger = logging.getLogger(__name__)


class UserNotFoundError(Exception):
    """目标用户不存在或无法解析用户ID"""
    pass


class UserTweetState:
    """单个用户的推文状态管理"""
    
    def __init__(self, username: str, sliding_window_size: int = 100):
        self.username = username.lower()
        self.last_timestamp = 0  # Unix时间戳
        self.sliding_window = []  # 存储最近的内容ID
        self.sliding_window_size = sliding_window_size
        self.last_updated = datetime.now().isoformat()
    
    def to_dict(self) -> Dict:
        """转换为字典格式"""
        return {
            'username': self.username,
            'last_timestamp': self.last_timestamp,
            'sliding_window': self.sliding_window,
            'sliding_window_size': self.sliding_window_size,
            'last_updated': self.last_updated
        }
    
    @classmethod
    def from_dict(cls, data: Dict) -> 'UserTweetState':
        """从字典创建实例"""
        instance = cls(
            username=data.get('username', ''),
            sliding_window_size=data.get('sliding_window_size', 100)
        )
        instance.last_timestamp = data.get('last_timestamp', 0)
        instance.sliding_window = data.get('sliding_window', [])
        instance.last_updated = data.get('last_updated', datetime.now().isoformat())
        return instance
    
    def update_timestamp(self, timestamp: int):
        """更新最新时间戳"""
        if timestamp > self.last_timestamp:
            self.last_timestamp = timestamp
            self.last_updated = datetime.now().isoformat()
    
    def add_content_id(self, content_id: str):
        """添加内容ID到滑动窗口"""
        if content_id not in self.sliding_window:
            self.sliding_window.append(content_id)
            # 保持滑动窗口大小
            if len(self.sliding_window) > self.sliding_window_size:
                self.sliding_window = self.sliding_window[-self.sliding_window_size:]
    
    def has_seen_content(self, content_id: str) -> bool:
        """检查是否已经见过这个内容"""
        return content_id in self.sliding_window
    
    def update_with_tweet(self, tweet: Dict):
        """使用推文数据更新状态"""
        # 更新时间戳
        timestamp = tweet.get('timestamp', 0)
        if isinstance(timestamp, str):
            try:
                # 如果是字符串格式的时间戳，转换为int
                timestamp = int(timestamp)
            except (ValueError, TypeError):
                timestamp = 0
        
        self.update_timestamp(timestamp)
        
        # 添加内容ID到滑动窗口（使用与去重相同的逻辑）
        # 如果是转推，使用原推文的ID
        if 'retweetedStatus' in tweet and tweet['retweetedStatus'].get('id'):
            content_id = str(tweet['retweetedStatus']['id'])
        # 如果是引用推文，使用原推文ID
        elif 'quotedStatus' in tweet and tweet['quotedStatus'].get('id'):
            content_id = f"qt_{tweet['quotedStatus']['id']}"
        # 使用推文自身的ID
        else:
            content_id = tweet.get('id', '')
        
        if content_id:
            self.add_content_id(str(content_id))
        
        # 更新最后更新时间
        self.last_updated = datetime.now().isoformat()


class TweetCache:
    """推文缓存管理器 - 支持JSON与SQLite后端的用户状态管理"""
    
    def __init__(self, cache_file: str = "tweet_cache.json", max_users: int = 1000):
        self.cache_file = Path(cache_file)
        self.use_sqlite = self.cache_file.suffix.lower() in {'.db', '.sqlite', '.sqlite3'}
        self.user_states: Dict[str, UserTweetState] = {}
        self.max_users = max_users  # 最大缓存用户数
        self.access_times: Dict[str, float] = {}  # 记录访问时间用于LRU
        if self.use_sqlite:
            self._init_sqlite()
        else:
            self.load_cache()

    # ---------- SQLite 后端 ----------
    def _init_sqlite(self):
        import sqlite3
        self.conn = sqlite3.connect(self.cache_file)
        self.conn.execute("PRAGMA journal_mode=WAL;")
        self.conn.execute("PRAGMA synchronous=NORMAL;")
        self.conn.execute(
            """
            CREATE TABLE IF NOT EXISTS tweet_state (
                username TEXT PRIMARY KEY,
                last_timestamp INTEGER DEFAULT 0,
                sliding_window TEXT DEFAULT '[]',
                sliding_window_size INTEGER DEFAULT 100,
                last_updated TEXT
            )
            """
        )
        # 创建系统状态表用于存储轮询索引等信息
        self.conn.execute(
            """
            CREATE TABLE IF NOT EXISTS system_state (
                key TEXT PRIMARY KEY,
                value TEXT NOT NULL
            )
            """
        )
        self.conn.commit()
    
    def load_cache(self):
        """加载缓存文件"""
        if self.use_sqlite:
            # 延迟加载，不把全部状态驻留内存，只在请求时读取
            self.user_states = {}
            logger.info("TweetCache 使用 SQLite 后端")
            return
        if self.cache_file.exists():
            try:
                with open(self.cache_file, 'r', encoding='utf-8') as f:
                    data = json.load(f)
                    
                # 兼容旧格式和新格式
                for username, user_data in data.items():
                    if isinstance(user_data, dict):
                        if 'last_timestamp' in user_data:
                            # 新格式
                            self.user_states[username] = UserTweetState.from_dict(user_data)
                        else:
                            # 旧格式，转换为新格式
                            state = UserTweetState(username)
                            # 尝试从旧格式获取信息
                            if 'last_updated' in user_data:
                                state.last_updated = user_data['last_updated']
                            self.user_states[username] = state
                    else:
                        # 非常旧的格式，创建新状态
                        self.user_states[username] = UserTweetState(username)
                
                logger.info(f"加载了 {len(self.user_states)} 个用户的推文状态")
            except Exception as e:
                logger.error(f"加载推文缓存失败: {e}")
                self.user_states = {}
        else:
            self.user_states = {}
    
    def save_cache(self):
        """保存缓存文件"""
        if self.use_sqlite:
            return  # SQLite 实时写入
        try:
            data = {
                username: state.to_dict()
                for username, state in self.user_states.items()
            }
            with open(self.cache_file, 'w', encoding='utf-8') as f:
                json.dump(data, f, ensure_ascii=False, indent=2)
            logger.debug("推文缓存已保存")
        except Exception as e:
            logger.error(f"保存推文缓存失败: {e}")
    
    def get_user_state(self, username: str, sliding_window_size: int = 100) -> UserTweetState:
        """获取用户状态，如果不存在则创建"""
        username = username.lower()
        
        # 更新访问时间
        self.access_times[username] = time.time()
        
        # 如果在内存中存在，直接返回
        if username in self.user_states:
            return self.user_states[username]
        
        # LRU 缓存管理: 如果超过最大用户数，清理最久未访问的
        if len(self.user_states) >= self.max_users:
            self._evict_lru_user()
        
        if self.use_sqlite:
            cur = self.conn.cursor()
            cur.execute("SELECT last_timestamp, sliding_window, sliding_window_size, last_updated FROM tweet_state WHERE username=?", (username,))
            row = cur.fetchone()
            if row:
                last_timestamp, sliding_json, size, last_updated = row
                state = UserTweetState(username, size or sliding_window_size)
                state.last_timestamp = int(last_timestamp or 0)
                try:
                    state.sliding_window = json.loads(sliding_json or '[]')
                except Exception:
                    state.sliding_window = []
                state.last_updated = last_updated or datetime.now().isoformat()
                self.user_states[username] = state
            else:
                state = UserTweetState(username, sliding_window_size)
                self.user_states[username] = state
                # 写入数据库但不提交，由外部事务控制
                cur.execute(
                    "INSERT OR REPLACE INTO tweet_state(username, last_timestamp, sliding_window, sliding_window_size, last_updated) VALUES (?, ?, ?, ?, ?)",
                    (username, state.last_timestamp, json.dumps(state.sliding_window), state.sliding_window_size, state.last_updated)
                )
                # 不在这里提交，由全局事务控制
                # self.conn.commit()  # 已移除：避免破坏全局事务
            return self.user_states[username]
        
        # JSON 后端：尝试从文件中重新加载
        if username not in self.user_states:
            # 重新加载文件以获取可能存在的状态
            self.load_cache()
            
            # 如果加载后仍不存在，创建新状态
            if username not in self.user_states:
                self.user_states[username] = UserTweetState(username, sliding_window_size)
                logger.debug(f"创建新用户状态: {username}")
            else:
                logger.debug(f"从文件恢复用户状态: {username}，last_timestamp: {self.user_states[username].last_timestamp}")
        
        return self.user_states[username]
    
    def _evict_lru_user(self):
        """清理最久未访问的用户（LRU淘汰）"""
        if not self.access_times:
            return
        
        # 找到最久未访问的用户
        oldest_user = min(self.access_times, key=self.access_times.get)
        
        # 在删除前保存状态（如果是 JSON 后端）
        if not self.use_sqlite and oldest_user in self.user_states:
            # 确保在删除前保存当前状态到文件
            self.save_cache()
        
        # 从内存中删除
        if oldest_user in self.user_states:
            state = self.user_states[oldest_user]
            # 压缩滑动窗口以减少内存占用
            if len(state.sliding_window) > 50:  # 保留最近的 50 个
                state.sliding_window = state.sliding_window[-50:]
            logger.debug(f"缓存LRU淘汰: 清理用户 {oldest_user}（保留时间戳: {state.last_timestamp}）")
            del self.user_states[oldest_user]
        
        if oldest_user in self.access_times:
            del self.access_times[oldest_user]
    
    def cleanup_old_cache(self, max_age_days: int = None):
        """清理过期缓存"""
        if max_age_days is None:
            max_age_days = 30
        if self.use_sqlite:
            cutoff_date = (datetime.now() - timedelta(days=max_age_days)).isoformat()
            cur = self.conn.cursor()
            cur.execute("SELECT username FROM tweet_state WHERE last_updated < ?", (cutoff_date,))
            stale_users = [row[0] for row in cur.fetchall()]
            # 不再删除数据库中的状态，避免丢失 last_timestamp
            if stale_users:
                # 仅移除内存中的缓存副本，必要时会按需重新加载
                for username in stale_users:
                    self.user_states.pop(username, None)
                    self.access_times.pop(username, None)
                logger.info(
                    "检测到 %d 个超过 %d 天未更新的用户状态，已跳过删除并保留增量缓存",
                    len(stale_users),
                    max_age_days,
                )
            return

        # JSON 后端的清理逻辑
        cutoff_date = datetime.now() - timedelta(days=max_age_days)
        cleaned_count = 0
        
        for username, state in list(self.user_states.items()):
            try:
                last_updated = datetime.fromisoformat(state.last_updated)
            except ValueError:
                last_updated = None

            if last_updated and last_updated < cutoff_date:
                # 仅压缩滑动窗口以释放内存，保留时间戳和用户状态
                # 保持最近的 sliding_window_size 个条目
                if len(state.sliding_window) > state.sliding_window_size:
                    state.sliding_window = state.sliding_window[-state.sliding_window_size:]
                    cleaned_count += 1
                # 重要：不要从 access_times 中删除，避免 LRU 误删除导致丢失时间戳
                # 更新访问时间，防止被 LRU 淘汰
                self.access_times[username] = time.time() - 86400  # 设置为 1 天前，保持较低优先级
            elif not last_updated:
                # 如果时间格式异常，仅压缩滑动窗口
                if len(state.sliding_window) > state.sliding_window_size:
                    state.sliding_window = state.sliding_window[-state.sliding_window_size:]
                    cleaned_count += 1
        
        if cleaned_count > 0:
            logger.info(
                "清理了 %d 个用户的过期滑动窗口数据，保留了时间戳用于增量更新",
                cleaned_count
            )
            # 保存更改
            self.save_cache()


class TwitterFetcher:
    """Twitter数据获取器"""
    
    def __init__(self, config: BotConfig):
        self.config = config
        # API 基础 URL（使用 RSS Hub）
        self.api_base_url = config.twitter_api_url
        self.cache = TweetCache(
            cache_file=config.tweet_cache_file,
            max_users=config.max_cache_users
        )
        self.running = False
        self.fetch_stats = {
            'total_fetches': 0,
            'successful_fetches': 0,
            'failed_fetches': 0,
            'new_tweets_found': 0,
            'last_run': None
        }
        # 创建共享的 HTTP session
        self.session: Optional[aiohttp.ClientSession] = None
    
    async def _ensure_session(self):
        """确保 HTTP session 已创建"""
        if self.session is None or self.session.closed:
            timeout = aiohttp.ClientTimeout(total=30)
            self.session = aiohttp.ClientSession(timeout=timeout)
    
    async def _fetch_user_json(self, username: str) -> Optional[Dict]:
        """
        从 RSS Hub API 获取用户推文的 JSON 数据
        
        Args:
            username: Twitter 用户名
            
        Returns:
            JSON 数据字典，失败返回 None
        """
        try:
            await self._ensure_session()
            
            # 构建 API URL
            url = f"{self.api_base_url}/{username}?format=json"
            
            logger.debug(f"正在从 API 获取 @{username} 的数据: {url}")
            
            async with self.session.get(url) as response:
                if response.status == 404:
                    logger.warning(f"用户 @{username} 不存在（404）")
                    raise UserNotFoundError(username)
                
                if response.status != 200:
                    logger.error(f"API 请求失败，状态码: {response.status}")
                    return None
                
                data = await response.json()
                
                # 检查返回数据是否有效
                if not isinstance(data, dict):
                    logger.error(f"API 返回的数据格式无效")
                    return None
                
                # 检查是否有推文数据
                items = data.get('items', [])
                logger.info(f"从 API 获取到 @{username} 的 {len(items)} 条推文")
                
                return data
                
        except UserNotFoundError:
            raise
        except Exception as e:
            logger.error(f"获取 @{username} 的 JSON 数据失败: {e}")
            return None
    
    async def fetch_user_tweets(self, username: str, get_all_for_new_user: bool = False) -> List[Dict]:
        """
        获取用户的最新推文 - 使用增强的过滤逻辑
        
        Args:
            username: Twitter用户名
            get_all_for_new_user: 是否为新用户获取全部推文（忽略时间戳过滤）
            
        Returns:
            过滤后的推文列表（按时间升序排列）
        """
        try:
            self.fetch_stats['total_fetches'] += 1
            
            # 使用 API 获取数据
            if get_all_for_new_user:
                logger.info(f"开始获取 @{username} 的全部推文（新用户）")
            else:
                logger.debug(f"开始获取 @{username} 的推文")
            
            json_data = await self._fetch_user_json(username)
            
            if not json_data:
                logger.warning(f"未获取到 @{username} 的数据")
                self.fetch_stats['failed_fetches'] += 1
                return []
            
            # 解析推文数据
            tweets = self._parse_tweets(json_data, username)
            
            # 使用新的过滤逻辑
            filtered_tweets = self._filter_tweets_with_enhanced_logic(username, tweets, get_all_for_new_user)
            
            if filtered_tweets:
                self.fetch_stats['new_tweets_found'] += len(filtered_tweets)
                if get_all_for_new_user:
                    logger.info(f"@{username} 作为新用户获取到 {len(filtered_tweets)} 条推文")
                else:
                    logger.info(f"@{username} 发现 {len(filtered_tweets)} 条新推文")
            
            self.fetch_stats['successful_fetches'] += 1
            return filtered_tweets
            
        except UserNotFoundError:
            raise
        except Exception as e:
            logger.error(f"获取 @{username} 推文失败: {e}")
            self.fetch_stats['failed_fetches'] += 1
            return []
    
    def _parse_tweets(self, json_data: Dict, username: str) -> List[Dict]:
        """解析推文数据（包括conversation中的推文）"""
        tweets = []
        seen_ids = set()  # 用于去重的推文ID集合
        
        try:
            # 根据返回的数据结构解析
            if isinstance(json_data, dict):
                if 'data' in json_data and isinstance(json_data['data'], list):
                    # 解析主推文列表
                    for item in json_data['data']:
                        tweet_id = item.get('id')
                        if tweet_id and tweet_id not in seen_ids:
                            tweets.append(item)
                            seen_ids.add(tweet_id)
                        elif not tweet_id:
                            # 如果推文没有ID，仍然添加（虽然不常见）
                            tweets.append(item)
                        
                        # 解析conversation字段中的推文（回复链）
                        if isinstance(item, dict) and 'conversation' in item:
                            conversation_tweets = item.get('conversation', [])
                            if isinstance(conversation_tweets, list):
                                # 分离用户自己的回复和其他人的回复
                                self_replies = []  # 用户自己的回复（将合并到主推文）
                                other_conv_tweets = []  # 其他人的回复（作为独立推文）
                                
                                for conv_tweet in conversation_tweets:
                                    conv_id = conv_tweet.get('id')
                                    # 检查是否已经见过这条推文
                                    if conv_id and conv_id in seen_ids:
                                        continue
                                    
                                    # 获取conversation中推文的作者
                                    conv_author = conv_tweet.get('user', {}).get('screenName', '').lower()
                                    
                                    # 判断是否是用户自己的回复
                                    if conv_author == username.lower():
                                        # 用户自己的回复，添加到self_replies
                                        if conv_id:
                                            self_replies.append(conv_tweet)
                                            seen_ids.add(conv_id)
                                    else:
                                        # 其他人的回复，作为独立推文处理
                                        if conv_id:
                                            conv_tweet['_from_conversation'] = True
                                            other_conv_tweets.append(conv_tweet)
                                            seen_ids.add(conv_id)
                                        elif not conv_id:
                                            conv_tweet['_from_conversation'] = True
                                            other_conv_tweets.append(conv_tweet)
                                
                                # 将用户自己的回复合并到主推文
                                if self_replies:
                                    item['_self_replies'] = self_replies
                                    logger.debug(f"@{username}: 推文 {tweet_id} 合并了 {len(self_replies)} 条自己的回复")
                                
                                # 将其他人的回复作为独立推文添加
                                tweets.extend(other_conv_tweets)
                elif isinstance(json_data, list):
                    for item in json_data:
                        tweet_id = item.get('id') if isinstance(item, dict) else None
                        if tweet_id and tweet_id not in seen_ids:
                            tweets.append(item)
                            seen_ids.add(tweet_id)
                        elif not tweet_id:
                            tweets.append(item)
                else:
                    tweets = [json_data]
            elif isinstance(json_data, list):
                for item in json_data:
                    tweet_id = item.get('id') if isinstance(item, dict) else None
                    if tweet_id and tweet_id not in seen_ids:
                        tweets.append(item)
                        seen_ids.add(tweet_id)
                    elif not tweet_id:
                        tweets.append(item)
            
            # 为每条推文添加用户名信息（如果缺失）
            for tweet in tweets:
                if 'user' not in tweet or not tweet['user'].get('screenName'):
                    if 'user' not in tweet:
                        tweet['user'] = {}
                    tweet['user']['screenName'] = username
            
            # 统计conversation推文数量
            total_conv = sum(1 for t in tweets if t.get('_from_conversation', False))
            if total_conv > 0:
                logger.debug(f"@{username}: 解析了 {len(tweets)} 条推文（其中 {total_conv} 条来自conversation，已去重）")
            else:
                logger.debug(f"@{username}: 解析了 {len(tweets)} 条推文（已去重）")
            return tweets
            
        except Exception as e:
            logger.error(f"解析推文数据失败: {e}")
            return []
    
    def _filter_tweets_with_enhanced_logic(self, username: str, tweets: List[Dict], get_all_for_new_user: bool = False) -> List[Dict]:
        """
        使用增强的过滤逻辑处理推文
        
        流程：
        1. 获取用户状态
        2. 时间戳过滤（增量更新，新用户可跳过）
        3. 媒体过滤（只保留有图片/视频的推文）
        4. 内容去重（基于滑动窗口）
        5. 应用其他内容过滤规则
        6. 更新用户状态
        7. 排序输出（时间升序）
        """
        if not tweets:
            return []
        
        # 步骤1: 获取用户状态
        log_media_details = getattr(self.config, 'log_media_filter_details', False)
        filter_config = self.config.filter_config
        sliding_window_size = filter_config.get('sliding_window_size', 100)
        user_state = self.cache.get_user_state(username, sliding_window_size)
        
        # 步骤2: 时间戳过滤 - 只处理比last_timestamp更新的推文（新用户可跳过）
        if filter_config.get('enable_timestamp_filtering', True) and not get_all_for_new_user:
            timestamp_filtered_tweets = []
            for tweet in tweets:
                tweet_timestamp = self._extract_timestamp(tweet)
                if tweet_timestamp > user_state.last_timestamp:
                    timestamp_filtered_tweets.append(tweet)
            logger.debug(f"@{username}: 时间戳过滤后剩余 {len(timestamp_filtered_tweets)} 条推文")
        else:
            timestamp_filtered_tweets = tweets
            if get_all_for_new_user:
                logger.debug(f"@{username}: 新用户跳过时间戳过滤，获取全部推文")
            else:
                logger.debug(f"@{username}: 禁用时间戳过滤")
        
        # 步骤3: 媒体过滤 - 只保留包含图片或视频的推文
        # conversation中的推文只保留大于30秒的视频
        if filter_config.get('media_only', True):
            media_filtered_tweets = []
            for tweet in timestamp_filtered_tweets:
                is_from_conv = tweet.get('_from_conversation', False)
                
                if is_from_conv:
                    # conversation推文：只保留大于30秒的视频
                    if self._has_long_video(tweet, min_duration=30):
                        media_filtered_tweets.append(tweet)
                    # 不再输出conversation过滤的详细日志
                else:
                    # 主推文：保留所有有媒体的推文
                    has_media = self._has_media(tweet)
                    if has_media:
                        media_filtered_tweets.append(tweet)
                    # 不再输出无媒体推文的详细日志
            # 统计过滤情况
            filtered_main = sum(1 for t in media_filtered_tweets if not t.get('_from_conversation', False))
            filtered_conv = sum(1 for t in media_filtered_tweets if t.get('_from_conversation', False))
            if log_media_details:
                if filtered_conv > 0:
                    logger.info(f"@{username}: 媒体过滤后剩余 {len(media_filtered_tweets)} 条（主: {filtered_main}, conv: {filtered_conv}）")
                else:
                    logger.info(f"@{username}: 媒体过滤后剩余 {len(media_filtered_tweets)} 条推文")
            else:
                logger.debug(f"@{username}: 媒体过滤后剩余 {len(media_filtered_tweets)} 条推文")
        else:
            media_filtered_tweets = timestamp_filtered_tweets
            logger.debug(f"@{username}: 禁用媒体过滤")
        
        # 步骤4: 内容去重 - 基于滑动窗口（新用户也参与去重，避免原推与转推重复）
        if filter_config.get('enable_content_deduplication', True):
            deduplicated_tweets = []
            for tweet in media_filtered_tweets:
                content_id = self._extract_content_id(tweet)
                tweet_id = tweet.get('id', 'unknown')
                if not user_state.has_seen_content(content_id):
                    deduplicated_tweets.append(tweet)
                    user_state.add_content_id(content_id)
                    logger.debug(f"@{username}: 推文 {tweet_id} (内容ID: {content_id}) 通过去重")
                else:
                    is_retweet = 'retweetedStatus' in tweet
                    is_quote = 'quotedStatus' in tweet
                    retweet_info = ""
                    if is_retweet:
                        original_id = tweet.get('retweetedStatus', {}).get('id', 'unknown')
                        retweet_info = f", 转推原推ID: {original_id}"
                    elif is_quote:
                        quote_id = tweet.get('quotedStatus', {}).get('id', 'unknown')
                        retweet_info = f", 引用推文ID: {quote_id}"
                    logger.debug(f"@{username}: 推文 {tweet_id} (内容ID: {content_id}) 被去重过滤{retweet_info}")
            logger.debug(f"@{username}: 去重后剩余 {len(deduplicated_tweets)} 条推文")
        else:
            deduplicated_tweets = media_filtered_tweets
            # 仍然需要记录见过的内容，即使不过滤
            for tweet in media_filtered_tweets:
                content_id = self._extract_content_id(tweet)
                user_state.add_content_id(content_id)
            logger.debug(f"@{username}: 跳过内容去重")
        
        # 步骤5: 应用其他内容过滤规则
        content_filtered_tweets = self._apply_content_filters(deduplicated_tweets)
        
        if len(content_filtered_tweets) != len(deduplicated_tweets):
            logger.debug(f"@{username}: 内容过滤后剩余 {len(content_filtered_tweets)} 条推文")
        # 如果数量没变化就不输出日志
        
        # 步骤6: 更新用户状态
        if content_filtered_tweets:
            # 更新最新时间戳
            latest_timestamp = max(self._extract_timestamp(tweet) for tweet in content_filtered_tweets)
            user_state.update_timestamp(latest_timestamp)
            # SQLite 后端时，写入数据库但不提交
            if self.cache.use_sqlite:
                cur = self.cache.conn.cursor()
                cur.execute(
                    "INSERT OR REPLACE INTO tweet_state(username, last_timestamp, sliding_window, sliding_window_size, last_updated) VALUES (?, ?, ?, ?, ?)",
                    (username.lower(), user_state.last_timestamp, json.dumps(user_state.sliding_window), user_state.sliding_window_size, user_state.last_updated)
                )
                # 不在这里提交，由全局事务控制
                # self.cache.conn.commit()  # 已移除：避免破坏全局事务
        
        # 步骤7: 排序输出 - 按createdAt时间戳升序排列
        content_filtered_tweets.sort(key=lambda t: self._extract_timestamp(t))
        
        # 最终结果日志
        if content_filtered_tweets:
            if log_media_details:
                logger.info(f"@{username}: 最终获得 {len(content_filtered_tweets)} 条新推文")
        else:
            logger.debug(f"@{username}: 没有新推文（已被过滤或全部是旧推文）")
        
        return content_filtered_tweets
    
    def _extract_timestamp(self, tweet: Dict) -> int:
        """提取推文的时间戳"""
        # 尝试多种可能的时间戳字段
        timestamp_fields = ['createdAt', 'created_at', 'timestamp']
        
        for field in timestamp_fields:
            if field in tweet and tweet[field]:
                try:
                    # 如果是Unix时间戳
                    if isinstance(tweet[field], (int, float)):
                        return int(tweet[field])
                    
                    # 如果是字符串格式的时间戳
                    if isinstance(tweet[field], str):
                        # 尝试解析为Unix时间戳
                        try:
                            return int(tweet[field])
                        except ValueError:
                            # 尝试解析为ISO格式日期
                            from datetime import datetime
                            dt = datetime.fromisoformat(tweet[field].replace('Z', '+00:00'))
                            return int(dt.timestamp())
                except Exception:
                    continue
        
        # 如果没有找到时间戳，使用推文ID作为代理（通常ID包含时间信息）
        tweet_id = tweet.get('id', '0')
        try:
            # Twitter雪花ID包含时间戳信息
            return int(tweet_id)
        except ValueError:
            return 0
    
    def _has_media(self, tweet: Dict) -> bool:
        """检查推文是否包含媒体（图片或视频）"""
        # 检查mediaEntities字段
        media_entities = tweet.get('mediaEntities', [])
        if media_entities:
            for media in media_entities:
                media_type = media.get('type', '').lower()
                if media_type in ['photo', 'video', 'animated_gif']:
                    return True
        
        # 检查其他可能的媒体字段
        if tweet.get('photos') or tweet.get('videos') or tweet.get('media'):
            return True
        
        # 检查转推的媒体
        if 'retweetedStatus' in tweet:
            return self._has_media(tweet['retweetedStatus'])
        
        # 没有媒体
        return False
    
    def _has_long_video(self, tweet: Dict, min_duration: int = 30) -> bool:
        """检查推文是否包含大于指定时长的视频（秒）"""
        # 检查mediaEntities字段
        media_entities = tweet.get('mediaEntities', [])
        if media_entities:
            for media in media_entities:
                media_type = media.get('type', '').lower()
                # 只检查视频，排除photo和animated_gif
                if media_type == 'video':
                    # 尝试获取视频时长
                    duration = media.get('duration', 0)
                    # duration可能是毫秒，需要转换为秒
                    if duration > 1000:  # 假设大于1000的是毫秒
                        duration_seconds = duration / 1000
                    else:
                        duration_seconds = duration
                    
                    if duration_seconds >= min_duration:
                        return True
        
        # 检查videos字段
        videos = tweet.get('videos', [])
        if videos:
            for video in videos:
                duration = video.get('duration', 0)
                if duration > 1000:
                    duration_seconds = duration / 1000
                else:
                    duration_seconds = duration
                
                if duration_seconds >= min_duration:
                    return True
        
        # 检查转推的视频
        if 'retweetedStatus' in tweet:
            return self._has_long_video(tweet['retweetedStatus'], min_duration)
        
        return False
    
    def _extract_content_id(self, tweet: Dict) -> str:
        """提取推文的内容ID用于去重"""
        # 如果是转推，使用原推文的ID（与原推保持同一内容ID，避免重复）
        if 'retweetedStatus' in tweet and tweet['retweetedStatus'].get('id'):
            return str(tweet['retweetedStatus']['id'])
        
        # 如果是引用推文，使用原推文ID
        if 'quotedStatus' in tweet and tweet['quotedStatus'].get('id'):
            return f"qt_{tweet['quotedStatus']['id']}"
        
        # 使用推文自身的ID
        return tweet.get('id', f"unknown_{hash(str(tweet))}")
    
    def _apply_content_filters(self, tweets: List[Dict]) -> List[Dict]:
        """应用配置的内容过滤规则"""
        if not tweets:
            return []
        
        filter_config = self.config.filter_config
        filtered_tweets = []
        
        for tweet in tweets:
            # 过滤转推
            if filter_config.get('filter_retweets', False) and tweet.get('retweetedStatus'):
                continue
            
            # 过滤回复
            if filter_config.get('filter_replies', False) and tweet.get('inReplyToStatusId'):
                continue
            
            # 检查内容长度
            content = tweet.get('text', '')
            min_length = filter_config.get('min_content_length', 1)
            if len(content.strip()) < min_length:
                continue
            
            # 检查推文年龄
            max_age_hours = filter_config.get('max_tweet_age_hours', 24)
            if max_age_hours > 0:
                tweet_timestamp = self._extract_timestamp(tweet)
                current_timestamp = int(datetime.now().timestamp())
                age_hours = (current_timestamp - tweet_timestamp) / 3600
                if age_hours > max_age_hours:
                    continue
            
            # 检查关键词黑名单
            blocked_keywords = filter_config.get('blocked_keywords', [])
            if blocked_keywords and self._contains_blocked_keyword(tweet, blocked_keywords):
                tweet_id = tweet.get('id', 'unknown')
                logger.debug(f"推文 {tweet_id} 包含黑名单关键词，已过滤")
                continue
            
            filtered_tweets.append(tweet)
        
        return filtered_tweets
    
    def _contains_blocked_keyword(self, tweet: Dict, blocked_keywords: List[str]) -> bool:
        """检查推文是否包含黑名单关键词"""
        log_media_details = getattr(self.config, 'log_media_filter_details', False)
        # 获取推文文本（处理转推情况）
        if 'retweetedStatus' in tweet:
            content = tweet['retweetedStatus'].get('text', '')
        else:
            content = tweet.get('text', '')
        
        # 合并用户自己的回复文本（如果有）
        self_replies = tweet.get('_self_replies', [])
        if self_replies:
            for reply in self_replies:
                reply_text = reply.get('text', '')
                if reply_text:
                    content += ' ' + reply_text
        
        # 转换为小写进行不区分大小写的匹配
        content_lower = content.lower()
        
        # 检查每个黑名单关键词
        for keyword in blocked_keywords:
            keyword_lower = keyword.lower()
            if keyword_lower in content_lower:
                if log_media_details:
                    logger.info(f"发现黑名单关键词: '{keyword}' 在推文中")
                else:
                    logger.debug(f"发现黑名单关键词: '{keyword}' 在推文中")
                return True
        
        return False
    
    async def batch_fetch_users(self, usernames: List[str], new_users: List[str] = None) -> Dict[str, List[Dict]]:
        """
        批量获取多个用户的推文
        
        Args:
            usernames: 用户名列表
            new_users: 新用户列表（这些用户会获取全部推文）
            
        Returns:
            用户名到推文列表的映射
        """
        results = {}
        new_users = new_users or []
        
        # 限制并发数
        semaphore = asyncio.Semaphore(self.config.max_concurrent_fetches)
        
        async def fetch_single_user(username: str):
            async with semaphore:
                is_new_user = username in new_users
                attempts = getattr(self.config, 'fetch_retry_attempts', 3)
                delay = max(0, getattr(self.config, 'fetch_retry_delay', 3))
                for attempt in range(1, max(1, attempts) + 1):
                    try:
                        tweets = await self.fetch_user_tweets(username, get_all_for_new_user=is_new_user)
                        results[username] = tweets
                        break
                    except UserNotFoundError:
                        results[username] = '__USER_NOT_FOUND__'
                        break
                    except Exception as e:
                        if attempt >= attempts:
                            logger.error(f"批量获取 @{username} 失败（已重试 {attempt} 次）: {e}")
                            results[username] = []
                        else:
                            logger.warning(
                                f"批量获取 @{username} 失败（第 {attempt} 次），{delay}s 后重试: {e}"
                            )
                            if delay > 0:
                                await asyncio.sleep(delay)
                        continue
                # 添加延迟避免 API 被限流（503 错误）
                request_delay = getattr(self.config, 'api_request_delay', 0.5)
                if request_delay > 0:
                    await asyncio.sleep(request_delay)

        # 创建任务
        tasks = [fetch_single_user(username) for username in usernames]
        
        # 执行任务
        await asyncio.gather(*tasks, return_exceptions=True)
        
        return results
    
    def get_fetch_stats(self) -> Dict:
        """获取获取统计信息"""
        stats = self.fetch_stats.copy()
        stats['success_rate'] = (
            self.fetch_stats['successful_fetches'] / max(1, self.fetch_stats['total_fetches'])
        ) * 100
        return stats
    
    def reset_stats(self):
        """重置统计信息"""
        self.fetch_stats = {
            'total_fetches': 0,
            'successful_fetches': 0,
            'failed_fetches': 0,
            'new_tweets_found': 0,
            'last_run': None
        }
    


class TweetScheduler:
    """推文定时获取和推送调度器"""
    
    def __init__(self, subscription_manager: SubscriptionManager, 
                 twitter_fetcher: TwitterFetcher, bot, config: BotConfig):
        self.subscription_manager = subscription_manager
        self.twitter_fetcher = twitter_fetcher
        self.bot = bot
        self.config = config
        self.running = False
        self.current_task = None
        self._sleep_task = None
        # 可调度的批处理间隔（秒），默认读取配置
        self.batch_interval_seconds = max(30, int(self.config.check_interval or 3600))
        # 记忆上次检查时间，用于支持动态调整间隔
        self._last_check = 0.0
        # 动态轮询相关
        self._next_interval = None  # 下次轮询间隔
    
    def _format_interval(self, seconds: int) -> str:
        """格式化时间间隔为人类可读的字符串"""
        if seconds < 60:
            return f"{seconds}秒"
        elif seconds < 3600:
            minutes = seconds // 60
            remaining_seconds = seconds % 60
            if remaining_seconds == 0:
                return f"{minutes}分钟"
            else:
                return f"{minutes}分{remaining_seconds}秒"
        else:
            hours = seconds // 3600
            remaining_minutes = (seconds % 3600) // 60
            if remaining_minutes == 0:
                return f"{hours}小时"
            else:
                return f"{hours}小时{remaining_minutes}分钟"
    
    def _calculate_dynamic_interval(self) -> int:
        """计算动态轮询间隔时间"""
        dynamic_config = self.config.config.get('dynamic_polling', {})
        
        # 如果未启用动态轮询，返回固定间隔
        if not dynamic_config.get('enabled', False):
            return self.batch_interval_seconds
        
        base_interval = dynamic_config.get('base_interval', self.config.check_interval)
        variation_percent = dynamic_config.get('variation_percent', 30)
        min_interval = dynamic_config.get('min_interval', base_interval // 2)
        max_interval = dynamic_config.get('max_interval', base_interval * 2)
        
        # 计算浮动范围
        variation = base_interval * (variation_percent / 100.0)
        
        # 生成随机间隔（在基础间隔±变化范围内）
        min_random = max(min_interval, base_interval - variation)
        max_random = min(max_interval, base_interval + variation)
        
        # 使用随机数生成器
        dynamic_interval = random.uniform(min_random, max_random)
        
        # 确保结果在允许范围内
        final_interval = max(min_interval, min(max_interval, int(dynamic_interval)))
        
        return final_interval
    
    async def start(self):
        """启动调度器"""
        if self.running:
            logger.warning("调度器已经在运行")
            return
        
        self.running = True
        # 计算初始间隔
        self._next_interval = self._calculate_dynamic_interval()
        interval_str = self._format_interval(self._next_interval)
        batch_size = self.config.user_batch_size
        
        dynamic_config = self.config.config.get('dynamic_polling', {})
        if dynamic_config.get('enabled', False):
            logger.info(f"推文调度器已启动（动态轮询模式），当前间隔 {interval_str}，每次处理 {batch_size} 个用户")
        else:
            logger.info(f"推文调度器已启动，间隔 {interval_str}，每次处理 {batch_size} 个用户")
        
        try:
            while self.running:
                current_time = datetime.now().timestamp()
                interval = self._next_interval or self.batch_interval_seconds
                last_check = self._last_check or 0
                elapsed = current_time - last_check

                if elapsed >= interval:
                    await self.check_hourly_users()
                    self._last_check = datetime.now().timestamp()

                    self._next_interval = self._calculate_dynamic_interval()
                    next_interval_str = self._format_interval(self._next_interval)

                    dynamic_config = self.config.config.get('dynamic_polling', {})
                    if dynamic_config.get('enabled', False):
                        logger.info(f"下次轮询间隔: {next_interval_str}")
                    continue

                remaining = max(1, int(interval - elapsed))

                try:
                    self._sleep_task = asyncio.create_task(asyncio.sleep(remaining))
                    await self._sleep_task
                except asyncio.CancelledError:
                    break
                finally:
                    self._sleep_task = None
                    
        except Exception as e:
            logger.error(f"调度器发生错误: {e}")
        finally:
            self.running = False
            if self._sleep_task and not self._sleep_task.done():
                self._sleep_task.cancel()
            logger.info("推文调度器已停止")
    
    async def stop(self):
        """停止调度器"""
        if not self.running:
            return
        
        logger.info("正在停止推文调度器...")
        self.running = False
        
        # 等待当前任务完成
        if self.current_task and not self.current_task.done():
            try:
                await asyncio.wait_for(self.current_task, timeout=30)
            except asyncio.TimeoutError:
                logger.warning("等待当前任务完成超时")

        if self._sleep_task and not self._sleep_task.done():
            self._sleep_task.cancel()
            try:
                await self._sleep_task
            except asyncio.CancelledError:
                pass
            finally:
                self._sleep_task = None
    
    async def check_hourly_users(self):
        """定时检查用户更新 - 统一处理待处理用户和常规用户"""
        try:
            # 获取当前间隔信息
            current_interval = getattr(self, '_next_interval', self.batch_interval_seconds)
            interval_str = self._format_interval(current_interval)
            
            dynamic_config = self.config.config.get('dynamic_polling', {})
            if dynamic_config.get('enabled', False):
                base_interval = dynamic_config.get('base_interval', self.config.check_interval)
                base_str = self._format_interval(base_interval)
                logger.info(f"开始定时用户检查（动态轮询：基础间隔 {base_str}，实际间隔 {interval_str}）...")
            else:
                logger.info(f"开始定时用户检查（固定间隔: {interval_str}）...")
            
            # 优先处理待处理用户
            await self.check_pending_users()
            
            # 然后处理常规用户
            await self.check_regular_users()
            
            # 清理过期缓存
            self.twitter_fetcher.cache.cleanup_old_cache(self.config.cache_cleanup_days)
            
            if dynamic_config.get('enabled', False):
                logger.info(f"定时用户检查完成（动态轮询间隔: {interval_str}）")
            else:
                logger.info(f"定时用户检查完成（固定间隔: {interval_str}）")
            
        except Exception as e:
            logger.error(f"定时用户检查时发生错误: {e}")
    
    async def check_regular_users(self):
        """检查所有订阅用户。处理完所有用户后统一提交事务"""
        transaction_started = False
        try:
            # 获取所有被订阅的用户
            all_users = self.subscription_manager.get_all_subscribed_users()

            if not all_users:
                return

            all_users_list = list(all_users)
            total_users = len(all_users_list)

            logger.info(f"本轮检查 {total_users} 个订阅用户")

            # 更新统计信息
            self.twitter_fetcher.fetch_stats['last_run'] = datetime.now().isoformat()

            # 开启全局事务
            if self.twitter_fetcher.cache.use_sqlite:
                conn = self.twitter_fetcher.cache.conn
                if conn.in_transaction:
                    logger.debug("已在事务中，跳过显式BEGIN")
                else:
                    try:
                        conn.execute("BEGIN IMMEDIATE TRANSACTION")
                        transaction_started = True
                        logger.info("开启全局事务，处理完所有用户后统一提交")
                    except Exception as e:
                        logger.warning(f"无法开启全局事务: {e}")

            # 启动抓取与处理的生产者消费者模型
            queue: asyncio.Queue = asyncio.Queue()

            async def producer():
                try:
                    results = await self.twitter_fetcher.batch_fetch_users(all_users_list, [])
                    for username, tweets in results.items():
                        await queue.put((username, tweets))
                finally:
                    for _ in range(worker_count):
                        await queue.put(None)

            async def consumer(worker_id: int):
                while True:
                    item = await queue.get()
                    if item is None:
                        queue.task_done()
                        break

                    username, tweets = item
                    try:
                        if isinstance(tweets, str) and tweets == '__USER_NOT_FOUND__':
                            await self._handle_user_not_found(username)
                            continue

                        if not tweets:
                            continue

                        # 不再为每个用户开启事务，使用全局事务
                        try:
                            await self.process_user_tweets(username, tweets)
                        except KeyboardInterrupt:
                            logger.warning(f"Worker {worker_id} @{username}: 中断，停止处理")
                            raise
                        except Exception as e:
                            logger.error(f"Worker {worker_id} @{username}: 处理推文失败: {e}")
                    finally:
                        queue.task_done()

            worker_count = getattr(self.config, 'fetch_worker_concurrency', 2)
            workers = [asyncio.create_task(consumer(i)) for i in range(worker_count)]
            producer_task = asyncio.create_task(producer())

            await asyncio.gather(producer_task)
            await queue.join()
            for worker in workers:
                await worker

            # 所有用户处理完成后，统一提交事务
            if transaction_started:
                self.twitter_fetcher.cache.conn.commit()
                logger.info("所有用户处理完成，事务已提交")
            
            logger.info("所有订阅用户检查完成")

        except KeyboardInterrupt:
            if transaction_started:
                self.twitter_fetcher.cache.conn.rollback()
                logger.warning("检测到中断，事务已回滚")
            raise
        except Exception as e:
            if transaction_started:
                self.twitter_fetcher.cache.conn.rollback()
                logger.error(f"检查订阅用户时发生错误，事务已回滚: {e}")
            raise
    
    async def check_pending_users(self):
        """检查待处理用户（每次处理的数量由配置决定）"""
        try:
            if not hasattr(self.bot, 'pending_users') or not self.bot.pending_users:
                return
            
            logger.info("开始检查待处理用户...")
            
            for chat_id, pending_list in list(self.bot.pending_users.items()):
                if not pending_list:
                    continue
                
                # 取出前面的用户（数量由配置决定）
                batch_size = self.config.user_batch_size
                batch = pending_list[:batch_size]
                remaining = pending_list[batch_size:]
                
                # 更新待处理列表
                if remaining:
                    self.bot.pending_users[chat_id] = remaining
                else:
                    del self.bot.pending_users[chat_id]
                
                logger.info(f"为群聊 {chat_id} 处理 {len(batch)} 个待处理用户")
                
                # 处理这批用户
                await self._process_pending_batch(chat_id, batch)
                
        except Exception as e:
            logger.error(f"检查待处理用户时发生错误: {e}")
    
    async def _process_pending_batch(self, chat_id: str, usernames: List[str]):
        """处理一批待处理用户（处理完所有用户后统一提交事务）"""
        total_new_tweets = 0
        transaction_started = False

        logger.info(f"开始处理 {len(usernames)} 个延迟订阅用户: {usernames}")

        # 开启全局事务
        if self.twitter_fetcher.cache.use_sqlite:
            conn = self.twitter_fetcher.cache.conn
            if conn.in_transaction:
                logger.debug("待处理批次: 已在事务中，跳过显式BEGIN")
            else:
                try:
                    conn.execute("BEGIN IMMEDIATE TRANSACTION")
                    transaction_started = True
                    logger.info("待处理批次: 开启全局事务")
                except Exception as e:
                    logger.warning(f"待处理批次: 无法开启事务: {e}")

        try:
            for username in usernames:
                logger.info(f"处理延迟用户 @{username}")

                # 检查是否为新用户
                user_state = self.twitter_fetcher.cache.get_user_state(username)
                is_new_user = user_state.last_timestamp == 0

                # 获取推文
                try:
                    tweets = await self.twitter_fetcher.fetch_user_tweets(
                        username,
                        get_all_for_new_user=is_new_user
                    )
                except UserNotFoundError:
                    await self._handle_user_not_found(username)
                    continue

                if not tweets:
                    logger.info(f"@{username} 暂无新推文")
                    continue

                try:
                    total_new_tweets += len(tweets)
                    logger.info(f"@{username} 获取到 {len(tweets)} 条推文")

                    for tweet in tweets:
                        await self.process_user_tweets(username, [tweet])

                except Exception as e:
                    logger.error(f"待处理 @{username}: 处理失败: {e}")
                    raise

            # 所有用户处理完成后，统一提交事务
            if transaction_started:
                self.twitter_fetcher.cache.conn.commit()
                logger.info(f"待处理批次完成，事务已提交，共推送 {total_new_tweets} 条推文")
            
            logger.info(f"延迟处理完成，共推送 {total_new_tweets} 条推文，群聊 {chat_id}")
            
        except KeyboardInterrupt:
            if transaction_started:
                self.twitter_fetcher.cache.conn.rollback()
            logger.warning(f"待处理批次: 检测到用户中断，事务已回滚")
            raise
        except Exception as e:
            if transaction_started:
                self.twitter_fetcher.cache.conn.rollback()
            logger.error(f"待处理批次: 处理失败，事务已回滚: {e}")
            raise

    async def _handle_user_not_found(self, username: str):
        """当用户不存在时：删除所有订阅并通知相关群聊"""
        try:
            username_clean = username.replace('@', '').lower().strip()
            chats = self.subscription_manager.get_chats_for_user(username_clean)
            if not chats:
                logger.info(f"用户 @{username_clean} 不存在，未发现相关订阅")
                return
            for chat_id in chats:
                # 移除订阅
                try:
                    self.subscription_manager.remove_subscriptions(str(chat_id), [username_clean])
                except Exception as e:
                    logger.error(f"从群聊 {chat_id} 移除 @{username_clean} 失败: {e}")
                # 通知消息
                try:
                    await self.bot.telegram_sender.send_notification(
                        str(chat_id), f"❌ 用户 @{username_clean} 不存在，已自动取消订阅"
                    )
                except Exception as e:
                    logger.error(f"向群聊 {chat_id} 发送不存在通知失败: {e}")
            logger.info(f"已移除 @{username_clean} 的全部订阅并通知相关群聊: {chats}")
        except Exception as e:
            logger.error(f"处理用户不存在失败 @{username}: {e}")
    
    async def process_user_tweets(self, username: str, tweets: List[Dict]):
        """处理单个用户的新推文"""
        try:
            successfully_sent_tweets = []

            for tweet in tweets:
                # 广播推文
                success = await self.bot.broadcast_tweet(tweet, username)

                if success:
                    successfully_sent_tweets.append(tweet)
                    logger.debug(f"@{username} 的推文 {tweet.get('id', 'unknown')} 发送成功")
                else:
                    logger.warning(f"@{username} 的推文 {tweet.get('id', 'unknown')} 发送失败，跳过缓存更新")

                # 单条发送限速已在 TelegramSender 内按 chat 控制

            # 只为成功发送的推文更新缓存
            if successfully_sent_tweets:
                logger.info(f"@{username}: {len(successfully_sent_tweets)}/{len(tweets)} 条推文发送成功，更新缓存")

                # 更新用户状态，只记录成功发送的推文
                user_state = self.twitter_fetcher.cache.get_user_state(username)
                for tweet in successfully_sent_tweets:
                    user_state.update_with_tweet(tweet)

                # 保存缓存
                if self.twitter_fetcher.cache.use_sqlite:
                    # SQLite 后端：需要手动持久化
                    cur = self.twitter_fetcher.cache.conn.cursor()
                    cur.execute(
                        "INSERT OR REPLACE INTO tweet_state(username, last_timestamp, sliding_window, sliding_window_size, last_updated) VALUES (?, ?, ?, ?, ?)",
                        (username.lower(), user_state.last_timestamp, json.dumps(user_state.sliding_window), user_state.sliding_window_size, user_state.last_updated)
                    )
                    # 不在这里提交，由批量事务控制
                else:
                    # JSON 后端：手动保存
                    self.twitter_fetcher.cache.save_cache()
            else:
                logger.warning(f"@{username}: 所有推文发送失败，不更新缓存")

        except KeyboardInterrupt:
            # 用户中断，向上传播
            logger.warning(f"@{username}: 检测到用户中断，停止处理...")
            raise

        except Exception as e:
            # 发生异常，记录日志并继续
            logger.error(f"@{username}: 处理推文时出错: {e}")
            raise
    
    async def manual_check_user(self, username: str) -> Dict:
        """手动检查单个用户的更新"""
        try:
            try:
                tweets = await self.twitter_fetcher.fetch_user_tweets(username)
            except UserNotFoundError:
                await self._handle_user_not_found(username)
                return {
                    'success': False,
                    'username': username,
                    'new_tweets': 0,
                    'message': f"用户 @{username} 不存在，已取消订阅"
                }
            
            if tweets:
                await self.process_user_tweets(username, tweets)
            
            return {
                'success': True,
                'username': username,
                'new_tweets': len(tweets),
                'message': f"@{username} 发现 {len(tweets)} 条新推文"
            }
            
        except Exception as e:
            logger.error(f"手动检查 @{username} 失败: {e}")
            return {
                'success': False,
                'username': username,
                'new_tweets': 0,
                'message': f"检查 @{username} 失败: {str(e)}"
            }
    
    def get_status(self) -> Dict:
        """获取调度器状态"""
        return {
            'running': self.running,
            'check_interval': self.batch_interval_seconds,
            'subscribed_users': len(self.subscription_manager.get_all_subscribed_users()),
            'fetch_stats': self.twitter_fetcher.get_fetch_stats()
        }

    def set_batch_interval(self, seconds: int):
        """设置批处理间隔（秒）"""
        seconds = max(30, int(seconds))
        previous_interval = self.config.check_interval
        dynamic_config = self.config.config.get('dynamic_polling', {}) or {}

        updates_made = False
        dynamic_changed = False

        if previous_interval != seconds:
            self.config.set('check_interval', seconds)
            updates_made = True

        # 始终更新基础间隔缓存，便于 fallback 使用
        self.batch_interval_seconds = seconds

        if dynamic_config.get('enabled', False):
            if dynamic_config.get('base_interval') != seconds:
                dynamic_config['base_interval'] = seconds
                dynamic_changed = True

            prev_default_min = max(30, previous_interval // 2)
            prev_default_max = previous_interval * 2
            new_min = max(30, seconds // 2)
            new_max = seconds * 2

            current_min = dynamic_config.get('min_interval')
            if current_min is None or current_min == prev_default_min:
                if current_min != new_min:
                    dynamic_config['min_interval'] = new_min
                    dynamic_changed = True

            current_max = dynamic_config.get('max_interval')
            if current_max is None or current_max == prev_default_max:
                if current_max != new_max:
                    dynamic_config['max_interval'] = new_max
                    dynamic_changed = True

            self.config.config['dynamic_polling'] = dynamic_config

            self._next_interval = self._calculate_dynamic_interval()
            next_interval_str = self._format_interval(self._next_interval)

            self._last_check = datetime.now().timestamp()

            interval_str = self._format_interval(seconds)
            logger.info(f"已更新动态轮询基础间隔为 {interval_str}（下次轮询间隔: {next_interval_str}）")
        else:
            self._last_check = datetime.now().timestamp()
            interval_str = self._format_interval(self.batch_interval_seconds)
            logger.info(f"已更新调度器间隔为 {interval_str}（下次轮询间隔: {interval_str}）")

        if updates_made or dynamic_changed:
            try:
                self.config.save_config()
            except Exception as e:
                logger.warning(f"保存配置失败: {e}")
