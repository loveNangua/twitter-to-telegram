import json
import logging
from pathlib import Path
from typing import Dict, Any, Optional

logger = logging.getLogger(__name__)


class BotConfig:
    """机器人配置管理"""
    
    DEFAULT_CONFIG = {
        # Telegram Bot 配置
        'bot_token': 'YOUR_BOT_TOKEN_HERE',
        'admin_ids': [],  # 管理员ID列表
        
        # Twitter API 配置
        'twitter_api_url': 'http://188.239.16.232:1200/sotwe/user',  # RSS Hub API 基础 URL
        
        # 订阅和推送配置
        'check_interval': 3600,  # 检查间隔（秒）- 1小时
        'dynamic_polling': {  # 动态轮询配置
            'enabled': False,  # 是否启用动态轮询
            'base_interval': 3600,  # 基础轮询间隔（秒）
            'variation_percent': 30,  # 浮动百分比（±%）
            'min_interval': 1800,  # 最小轮询间隔（秒）
            'max_interval': 7200,  # 最大轮询间隔（秒）
        },
        'max_concurrent_fetches': 5,  # 最大并发获取数
        'rate_limit_delay': 2.0,  # 速率限制延迟（秒）
        'immediate_fetch_on_subscribe': True,  # 订阅时立即获取推文
        'user_batch_size': 5,  # 每次检查的用户数量
        
        # 媒体处理配置
        'max_video_size_mb': 50,  # 视频大小限制（MB）
        'max_photo_size_mb': 10,  # 图片大小限制（MB）
        'max_animation_size_mb': 50,  # 动画大小限制（MB）
        'max_media_group_size': 10,  # 媒体组最大数量
        'send_video_thumbnails': True,  # 是否发送视频缩略图
        'show_video_info': True,  # 是否显示视频详细信息

        # 智能视频下载配置
        'enable_smart_download': True,  # 是否启用智能下载
        'use_local_bot_api': True,  # 是否使用自建Bot API
        'local_bot_api_url': 'http://twitter-to-telegram.zeabur.app',  # 自建Bot API地址
        'video_download_dir': 'downloads/videos',  # 视频下载目录
        'auto_cleanup_downloads': True,  # 是否自动清理下载文件
        'download_timeout': 300,  # 下载超时（秒）
        'media_worker_concurrency': 1,  # 下载处理线程数
        'media_upload_concurrency': 1,  # 上传并发限制
        'log_media_filter_details': False,  # 是否输出详细媒体过滤日志
        'fetch_retry_attempts': 3,  # 获取推文失败时的重试次数
        'fetch_retry_delay': 3,  # 获取推文失败时的重试间隔（秒）
        'media_worker_concurrency': 1,  # 下载处理线程数
        'media_upload_concurrency': 1,  # 上传并发限制
        
        # 重试和错误处理配置
        'retry_attempts': 5,  # 重试次数
        'retry_delay': 3,  # 重试延迟（秒）
        'request_timeout': 60,  # 请求超时（秒）
        'send_delay': 1.5,  # 发送消息间隔（秒）
        # 新增：按 chat 限速（秒）。适当放慢，默认1.5秒更稳
        'chat_rate_limit_sec': 1.5,
        
        # Telegram连接配置
        'telegram_config': {
            'pool_timeout': 120,  # 连接池超时（秒）
            'read_timeout': 60,   # 读取超时（秒）
            'write_timeout': 60,  # 写入超时（秒）
            'connect_timeout': 30, # 连接超时（秒）
            'pool_size': 20       # 连接池大小
        },
        
        # 缓存和存储配置
        'temp_dir': 'temp_media',
        'subscriptions_file': 'subscriptions.db',
        'tweet_cache_file': 'tweet_cache.db',
        'cache_cleanup_days': 30,  # 缓存清理天数
        
        # 日志配置
        'enable_logging': True,
        'log_level': 'INFO',
        'log_file': None,  # 日志文件路径，None表示只输出到控制台
        
        # Twitter爬虫配置
        'scraper_config': {
            'headless': True,
            'timeout': 30,
            'retry_times': 3,
            'wait_time': 2
        },
        
        # 推文过滤配置
        'filter_config': {
            'max_tweet_age_hours': 24,  # 只推送24小时内的推文
            'filter_retweets': False,  # 是否过滤转推
            'filter_replies': False,  # 是否过滤回复
            'min_content_length': 1,  # 最小内容长度
            'media_only': True,  # 只推送包含媒体的推文
            'sliding_window_size': 100,  # 去重滑动窗口大小
            'enable_content_deduplication': True,  # 启用内容去重
            'enable_timestamp_filtering': True,  # 启用时间戳增量过滤
        }
    }
    
    def __init__(self, config_file: str = "bot_config.json"):
        self.config_file = Path(config_file)
        self.config = {}
        self.load_config()
    
    def load_config(self):
        """加载配置文件"""
        if self.config_file.exists():
            try:
                with open(self.config_file, 'r', encoding='utf-8') as f:
                    file_config = json.load(f)
                    # 合并默认配置和文件配置
                    self.config = {**self.DEFAULT_CONFIG, **file_config}
                logger.info(f"配置文件已加载: {self.config_file}")
            except Exception as e:
                logger.error(f"加载配置文件失败: {e}")
                self.create_default_config()
        else:
            self.create_default_config()
    
    def create_default_config(self):
        """创建默认配置文件"""
        try:
            with open(self.config_file, 'w', encoding='utf-8') as f:
                json.dump(self.DEFAULT_CONFIG, f, indent=2, ensure_ascii=False)
            logger.info(f"已创建默认配置文件: {self.config_file}")
            self.config = self.DEFAULT_CONFIG.copy()
        except Exception as e:
            logger.error(f"创建配置文件失败: {e}")
            self.config = self.DEFAULT_CONFIG.copy()
    
    def save_config(self):
        """保存配置文件"""
        try:
            with open(self.config_file, 'w', encoding='utf-8') as f:
                json.dump(self.config, f, indent=2, ensure_ascii=False)
            logger.info("配置文件已保存")
        except Exception as e:
            logger.error(f"保存配置文件失败: {e}")
    
    def get(self, key: str, default: Any = None) -> Any:
        """获取配置值"""
        return self.config.get(key, default)
    
    def set(self, key: str, value: Any):
        """设置配置值"""
        self.config[key] = value
    
    def update(self, updates: Dict[str, Any]):
        """批量更新配置"""
        self.config.update(updates)
    
    def validate(self) -> Dict[str, str]:
        """验证配置，返回错误信息"""
        errors = {}
        
        # 检查必需的配置
        if not self.config.get('bot_token') or self.config['bot_token'] == 'YOUR_BOT_TOKEN_HERE':
            errors['bot_token'] = 'Bot Token 未配置'
        
        # 检查数值配置
        numeric_configs = [
            ('check_interval', 30, 86400),  # 30秒到24小时
            ('max_video_size_mb', 1, 100),  # 1MB到100MB
            ('max_concurrent_fetches', 1, 50),  # 1到50个并发
            ('retry_attempts', 1, 10),  # 1到10次重试
            ('retry_delay', 1, 60),  # 1到60秒
            ('user_batch_size', 1, 10000),  # 1到10000个用户
        ]
        
        for key, min_val, max_val in numeric_configs:
            value = self.config.get(key)
            if not isinstance(value, (int, float)) or value < min_val or value > max_val:
                errors[key] = f'{key} 必须是 {min_val} 到 {max_val} 之间的数值'
        
        # 检查日志级别
        valid_log_levels = ['DEBUG', 'INFO', 'WARNING', 'ERROR', 'CRITICAL']
        if self.config.get('log_level') not in valid_log_levels:
            errors['log_level'] = f'log_level 必须是以下之一: {", ".join(valid_log_levels)}'
        
        return errors
    
    def is_admin(self, user_id: int) -> bool:
        """检查用户是否为管理员"""
        admin_ids = self.config.get('admin_ids', [])
        return user_id in admin_ids
    
    def add_admin(self, user_id: int):
        """添加管理员"""
        admin_ids = self.config.get('admin_ids', [])
        if user_id not in admin_ids:
            admin_ids.append(user_id)
            self.config['admin_ids'] = admin_ids
    
    def remove_admin(self, user_id: int):
        """移除管理员"""
        admin_ids = self.config.get('admin_ids', [])
        if user_id in admin_ids:
            admin_ids.remove(user_id)
            self.config['admin_ids'] = admin_ids
    
    @property
    def bot_token(self) -> str:
        return self.config.get('bot_token', '')
    
    @property
    def twitter_api_url(self) -> str:
        return self.config.get('twitter_api_url', 'http://188.239.16.232:1200/sotwe/user')
    
    @property
    def cf_worker_url(self) -> str:
        return self.config.get('cf_worker_url', 'https://tgbot.adorerx0107.workers.dev')
    
    @property
    def check_interval(self) -> int:
        return self.config.get('check_interval', 300)
    
    @property
    def max_video_size_mb(self) -> int:
        return self.config.get('max_video_size_mb', 50)
    
    
    @property
    def admin_ids(self) -> list:
        return self.config.get('admin_ids', [])
    
    @property
    def enable_logging(self) -> bool:
        return self.config.get('enable_logging', True)
    
    @property
    def log_level(self) -> str:
        return self.config.get('log_level', 'INFO')
    
    @property
    def temp_dir(self) -> str:
        return self.config.get('temp_dir', 'temp_media')
    
    @property
    def subscriptions_file(self) -> str:
        return self.config.get('subscriptions_file', 'subscriptions.json')
    
    @property
    def tweet_cache_file(self) -> str:
        return self.config.get('tweet_cache_file', 'tweet_cache.json')
    
    @property
    def max_concurrent_fetches(self) -> int:
        return self.config.get('max_concurrent_fetches', 10)
    
    @property
    def retry_attempts(self) -> int:
        return self.config.get('retry_attempts', 3)
    
    @property
    def retry_delay(self) -> int:
        return self.config.get('retry_delay', 5)
    
    @property
    def rate_limit_delay(self) -> float:
        return self.config.get('rate_limit_delay', 1.0)

    @property
    def chat_rate_limit_sec(self) -> float:
        return self.config.get('chat_rate_limit_sec', 1.0)
    
    @property
    def immediate_fetch_on_subscribe(self) -> bool:
        return self.config.get('immediate_fetch_on_subscribe', True)
    
    @property
    def user_batch_size(self) -> int:
        return self.config.get('user_batch_size', 5)
    
    # 媒体配置属性
    @property
    def max_photo_size_mb(self) -> int:
        return self.config.get('max_photo_size_mb', 10)
    
    @property
    def max_animation_size_mb(self) -> int:
        return self.config.get('max_animation_size_mb', 50)
    
    @property
    def max_media_group_size(self) -> int:
        return self.config.get('max_media_group_size', 10)
    
    @property
    def send_video_thumbnails(self) -> bool:
        return self.config.get('send_video_thumbnails', True)
    
    @property
    def show_video_info(self) -> bool:
        return self.config.get('show_video_info', True)
    
    # 重试配置属性
    @property
    def request_timeout(self) -> int:
        return self.config.get('request_timeout', 30)
    
    # 缓存配置属性
    @property
    def cache_cleanup_days(self) -> int:
        return self.config.get('cache_cleanup_days', 7)
    
    @property
    def max_cache_users(self) -> int:
        return self.config.get('max_cache_users', 1000)
    
    # 内存管理配置属性
    @property
    def memory_threshold_mb(self) -> int:
        return self.config.get('memory_threshold_mb', 500)
    
    @property
    def memory_check_interval(self) -> int:
        return self.config.get('memory_check_interval', 300)
    
    @property
    def log_file(self) -> Optional[str]:
        return self.config.get('log_file')
    
    @property
    def proxy_config(self) -> Dict[str, Any]:
        """Get proxy configuration"""
        proxy = self.config.get('proxy')
        if isinstance(proxy, dict):
            return proxy
        return {}
    
    def get_proxy_url(self) -> Optional[str]:
        """返回代理URL，如果未配置则为None"""
        proxy = self.proxy_config
        url = proxy.get('url') if proxy else None
        if url:
            return str(url)
        return None
    
    # 爬虫配置属性
    @property
    def scraper_config(self) -> Dict:
        return self.config.get('scraper_config', {
            'headless': True,
            'timeout': 30,
            'retry_times': 3,
            'wait_time': 2
        })
    
    # 过滤配置属性
    @property
    def filter_config(self) -> Dict:
        return self.config.get('filter_config', {
            'max_tweet_age_hours': 24,
            'filter_retweets': False,
            'filter_replies': False,
            'min_content_length': 1,
        })

    # 智能下载配置属性
    @property
    def enable_smart_download(self) -> bool:
        return self.config.get('enable_smart_download', True)

    @property
    def use_local_bot_api(self) -> bool:
        return self.config.get('use_local_bot_api', True)

    @property
    def local_bot_api_url(self) -> str:
        return self.config.get('local_bot_api_url', 'http://twitter-to-telegram.zeabur.app')

    @property
    def video_download_dir(self) -> str:
        return self.config.get('video_download_dir', 'downloads/videos')

    @property
    def auto_cleanup_downloads(self) -> bool:
        return self.config.get('auto_cleanup_downloads', True)

    @property
    def download_timeout(self) -> int:
        return self.config.get('download_timeout', 300)

    @property
    def media_worker_concurrency(self) -> int:
        return self.config.get('media_worker_concurrency', 1)

    @property
    def media_upload_concurrency(self) -> int:
        return self.config.get('media_upload_concurrency', 1)

    @property
    def log_media_filter_details(self) -> bool:
        return self.config.get('log_media_filter_details', False)

    @property
    def fetch_retry_attempts(self) -> int:
        return self.config.get('fetch_retry_attempts', 3)

    @property
    def fetch_retry_delay(self) -> int:
        return self.config.get('fetch_retry_delay', 3)

    @property
    def fetch_worker_concurrency(self) -> int:
        return self.config.get('fetch_worker_concurrency', 2)
    
    def setup_logging(self):
        """设置日志配置"""
        if not self.enable_logging:
            return
        
        # 配置日志格式
        log_format = '%(asctime)s - %(name)s - %(levelname)s - %(message)s'
        
        # 设置日志级别
        log_level = getattr(logging, self.log_level.upper(), logging.INFO)
        
        # 配置日志处理器
        handlers = []
        
        # 控制台处理器
        console_handler = logging.StreamHandler()
        console_handler.setFormatter(logging.Formatter(log_format, datefmt='%Y-%m-%d %H:%M:%S'))
        handlers.append(console_handler)
        
        # 文件处理器（如果配置了日志文件）
        if self.log_file:
            try:
                log_file_path = Path(self.log_file)
                log_file_path.parent.mkdir(parents=True, exist_ok=True)
                file_handler = logging.FileHandler(log_file_path, encoding='utf-8')
                file_handler.setFormatter(logging.Formatter(log_format, datefmt='%Y-%m-%d %H:%M:%S'))
                handlers.append(file_handler)
            except Exception as e:
                print(f"警告: 无法创建日志文件 {self.log_file}: {e}")
        
        # 配置基础日志
        logging.basicConfig(
            level=log_level,
            handlers=handlers,
            force=True  # 强制重新配置
        )
        
        # 设置第三方库日志级别
        logging.getLogger('telegram').setLevel(logging.WARNING)
        logging.getLogger('httpx').setLevel(logging.WARNING)
        logging.getLogger('httpcore').setLevel(logging.WARNING)
        logging.getLogger('httpcore.http11').setLevel(logging.WARNING)
        logging.getLogger('httpcore.connection').setLevel(logging.WARNING)
        logging.getLogger('httpcore.proxy').setLevel(logging.WARNING)
        logging.getLogger('aiohttp').setLevel(logging.WARNING)
        logging.getLogger('urllib3').setLevel(logging.WARNING)
    
    def update_user_batch_size_from_db(self):
        """从数据库动态更新 user_batch_size 为订阅用户总数"""
        try:
            import sqlite3
            from pathlib import Path
            
            db_path = Path(self.subscriptions_file)
            if not db_path.exists():
                logger.warning(f"订阅数据库文件不存在: {db_path}")
                return
            
            conn = sqlite3.connect(str(db_path))
            cursor = conn.cursor()
            cursor.execute("SELECT COUNT(DISTINCT username) FROM subscriptions")
            total_users = cursor.fetchone()[0]
            conn.close()
            
            # 确保至少为1，最大为10000
            batch_size = max(1, min(total_users, 10000))
            
            if batch_size != self.config.get('user_batch_size', 5):
                old_size = self.config.get('user_batch_size', 5)
                self.config['user_batch_size'] = batch_size
                logger.info(f"已更新 user_batch_size: {old_size} -> {batch_size} (订阅用户总数: {total_users})")
                return True
            
            return False
            
        except Exception as e:
            logger.error(f"更新 user_batch_size 失败: {e}")
            return False

    def __repr__(self):
        """字符串表示"""
        safe_config = self.config.copy()
        # 隐藏敏感信息
        if 'bot_token' in safe_config and safe_config['bot_token'] != 'YOUR_BOT_TOKEN_HERE':
            safe_config['bot_token'] = '***'
        return f"BotConfig({safe_config})"


# 配置验证装饰器
def require_valid_config(func):
    """装饰器：要求配置有效"""
    def wrapper(self, *args, **kwargs):
        errors = self.config.validate()
        if errors:
            error_msg = "配置验证失败:\n" + "\n".join(f"- {k}: {v}" for k, v in errors.items())
            raise ValueError(error_msg)
        return func(self, *args, **kwargs)
    return wrapper
