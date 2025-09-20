# 长期运行内存问题深度分析

## 测试结果总结

短期测试（2分钟）显示内存使用相对稳定，甚至有所下降（从 52.61 MB 降至 51.55 MB）。但在长期运行的情况下，仍有几个潜在的内存增长风险需要关注。

## 可能导致长期内存增长的问题

### 1. 🔴 **推文缓存无限增长问题**

**位置**: `twitter_fetcher.py` - `TweetCache` 和 `UserTweetState` 类

**问题描述**:
```python
class UserTweetState:
    def __init__(self, username: str, sliding_window_size: int = 100):
        self.sliding_window = []  # 虽然有大小限制
        # 但用户状态本身会无限积累

class TweetCache:
    def __init__(self):
        self.user_states: Dict[str, UserTweetState] = {}  # 无限增长
```

**长期影响**:
- 每个新用户都会创建一个 `UserTweetState` 对象
- 用户状态永远不会自动清理（除非调用 `cleanup_old_cache`）
- 如果 Bot 订阅了很多用户，内存会持续增长

**预计增长率**: 
- 每个用户状态约 1-2 KB
- 1000个用户 = 1-2 MB
- 10000个用户 = 10-20 MB

**修复方案**:
```python
class TweetCache:
    def __init__(self, cache_file: str = "tweet_cache.json", max_users: int = 1000):
        self.max_users = max_users
        self.user_states: Dict[str, UserTweetState] = {}
        self.access_times: Dict[str, float] = {}  # 记录访问时间
        
    def get_user_state(self, username: str, sliding_window_size: int = 100):
        username = username.lower()
        
        # 如果超过最大用户数，清理最久未访问的
        if len(self.user_states) >= self.max_users and username not in self.user_states:
            self._evict_lru_user()
        
        # 更新访问时间
        self.access_times[username] = time.time()
        
        # ... 其余代码
        
    def _evict_lru_user(self):
        """清理最久未访问的用户"""
        if not self.access_times:
            return
        
        oldest_user = min(self.access_times, key=self.access_times.get)
        del self.user_states[oldest_user]
        del self.access_times[oldest_user]
        logger.debug(f"清理缓存用户: {oldest_user}")
```

### 2. 🟡 **浏览器进程内存泄露**

**位置**: `CFScraper` 类（通过 DrissionPage）

**问题描述**:
- 每次创建 `TwitterFetcher` 都会启动新的 Chrome 进程
- Chrome 进程可能不会被正确关闭
- Chrome 的缓存和临时文件会积累

**长期影响**:
- Chrome 进程内存使用可能从 50MB 增长到几百MB
- 临时文件目录可能占用大量磁盘空间

**修复方案**:
```python
class CFScraper:
    _instance = None
    _driver = None
    
    def __new__(cls):
        if cls._instance is None:
            cls._instance = super().__new__(cls)
        return cls._instance
    
    def __init__(self):
        if self._driver is None:
            self._initialize_driver()
    
    def _initialize_driver(self):
        # 初始化浏览器，使用单例模式
        pass
        
    def cleanup(self):
        """定期清理浏览器缓存"""
        if self._driver:
            self._driver.execute_script("window.localStorage.clear();")
            self._driver.execute_script("window.sessionStorage.clear();")
            self._driver.delete_all_cookies()
```

### 3. 🟡 **未清理的异步任务**

**位置**: `bot_main.py` - 异步任务管理

**问题描述**:
```python
# 当前代码中
self.bot_task = asyncio.create_task(self.bot.run_polling())
self.scheduler_task = asyncio.create_task(self.scheduler.start())
```

如果任务异常退出但没有正确清理，可能导致任务对象积累。

**长期影响**:
- 每个未清理的任务约占用 1-10 KB
- 如果频繁重启任务，内存会缓慢增长

**修复方案**:
```python
class BotManager:
    def __init__(self):
        self._tasks = set()  # 跟踪所有任务
        
    async def create_monitored_task(self, coro):
        """创建受监控的任务"""
        task = asyncio.create_task(coro)
        self._tasks.add(task)
        task.add_done_callback(self._tasks.discard)
        return task
    
    async def cleanup_all_tasks(self):
        """清理所有任务"""
        for task in self._tasks:
            if not task.done():
                task.cancel()
        await asyncio.gather(*self._tasks, return_exceptions=True)
        self._tasks.clear()
```

### 4. 🟢 **SQLite 连接积累**

**位置**: `subscription_manager.py`, `twitter_fetcher.py`

**当前实现**: 基本正确，但可以优化

**潜在问题**:
- SQLite 连接没有使用连接池
- WAL 模式可能导致 WAL 文件无限增长

**修复方案**:
```python
class DatabaseManager:
    def __init__(self, db_file):
        self.db_file = db_file
        self.conn = None
        
    def get_connection(self):
        if self.conn is None:
            self.conn = sqlite3.connect(self.db_file)
            self.conn.execute("PRAGMA journal_mode=WAL;")
            self.conn.execute("PRAGMA wal_autocheckpoint=100;")  # 自动checkpoint
        return self.conn
    
    def vacuum(self):
        """定期清理数据库"""
        if self.conn:
            self.conn.execute("VACUUM;")
            self.conn.execute("PRAGMA wal_checkpoint(TRUNCATE);")  # 清理WAL文件
```

### 5. 🟡 **日志文件增长**

**问题**: 如果配置了文件日志，日志文件会无限增长

**修复方案**:
```python
from logging.handlers import RotatingFileHandler

def setup_logging():
    handler = RotatingFileHandler(
        'bot.log', 
        maxBytes=10*1024*1024,  # 10MB
        backupCount=5  # 保留5个备份
    )
    logging.getLogger().addHandler(handler)
```

## 内存监控建议

### 1. 添加定期清理任务

```python
class MemoryManager:
    def __init__(self, bot_manager):
        self.bot_manager = bot_manager
        self.last_cleanup = time.time()
        
    async def periodic_cleanup(self):
        """每小时执行一次清理"""
        while True:
            try:
                await asyncio.sleep(3600)  # 1小时
                
                # 1. 清理推文缓存
                if hasattr(self.bot_manager, 'twitter_fetcher'):
                    cache = self.bot_manager.twitter_fetcher.cache
                    cache.cleanup_old_cache(max_age_days=7)
                    
                # 2. 强制垃圾回收
                collected = gc.collect()
                logger.info(f"定期垃圾回收，清理了 {collected} 个对象")
                
                # 3. 清理数据库
                if hasattr(cache, 'conn') and cache.use_sqlite:
                    cache.conn.execute("PRAGMA wal_checkpoint(TRUNCATE);")
                
                # 4. 记录内存使用
                process = psutil.Process()
                memory_mb = process.memory_info().rss / 1024 / 1024
                logger.info(f"当前内存使用: {memory_mb:.2f} MB")
                
                # 5. 如果内存超过阈值，触发深度清理
                if memory_mb > 500:  # 500MB
                    await self.deep_cleanup()
                    
            except Exception as e:
                logger.error(f"定期清理失败: {e}")
    
    async def deep_cleanup(self):
        """深度清理内存"""
        logger.warning("触发深度内存清理...")
        
        # 1. 清理所有缓存
        if hasattr(self.bot_manager, 'twitter_fetcher'):
            self.bot_manager.twitter_fetcher.cache.user_states.clear()
            
        # 2. 重启调度器
        if self.bot_manager.scheduler_task:
            self.bot_manager.scheduler_task.cancel()
            await asyncio.sleep(1)
            self.bot_manager.scheduler_task = asyncio.create_task(
                self.bot_manager.scheduler.start()
            )
```

### 2. 添加内存使用告警

```python
class MemoryAlertSystem:
    def __init__(self, threshold_mb=800, alert_callback=None):
        self.threshold_mb = threshold_mb
        self.alert_callback = alert_callback
        self.process = psutil.Process()
        
    async def monitor(self):
        """监控内存使用"""
        while True:
            try:
                memory_mb = self.process.memory_info().rss / 1024 / 1024
                
                if memory_mb > self.threshold_mb:
                    message = f"⚠️ 内存使用过高: {memory_mb:.2f} MB (阈值: {self.threshold_mb} MB)"
                    logger.warning(message)
                    
                    if self.alert_callback:
                        await self.alert_callback(message)
                        
                    # 触发自动重启（可选）
                    if memory_mb > self.threshold_mb * 1.5:
                        logger.error("内存严重超标，准备重启...")
                        os._exit(1)  # 让 systemd 或 supervisor 重启进程
                        
                await asyncio.sleep(60)  # 每分钟检查一次
                
            except Exception as e:
                logger.error(f"内存监控失败: {e}")
                await asyncio.sleep(60)
```

## 长期运行预测

基于分析，在正常使用情况下的内存增长预测：

| 时间 | 预计内存使用 | 主要贡献因素 |
|------|------------|-----------|
| 初始 | 50-60 MB | 基础组件 |
| 1小时 | 60-80 MB | 缓存增长 |
| 6小时 | 80-120 MB | 用户状态积累 |
| 24小时 | 100-200 MB | 缓存+日志+临时数据 |
| 7天 | 200-400 MB | 如果没有清理机制 |
| 30天 | 400-800 MB | 严重情况下 |

## 结论

1. **短期内存稳定性**: ✅ 良好
   - 垃圾回收正常工作
   - 没有明显的内存泄露

2. **长期内存风险**: ⚠️ 中等
   - 主要风险来自缓存增长
   - Chrome 进程可能造成问题
   - 需要定期清理机制

3. **建议优先修复**:
   - 实现 `TweetCache` 的 LRU 淘汰机制
   - 添加定期清理任务
   - 监控内存使用并设置告警

4. **生产环境建议**:
   - 设置最大内存限制（systemd 的 MemoryLimit）
   - 配置自动重启机制
   - 实施日志轮转
   - 每天定时重启（可选）

通过实施这些改进，Bot 应该能够稳定运行数周甚至数月而不会出现内存问题。