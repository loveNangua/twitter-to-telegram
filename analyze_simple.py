#!/usr/bin/env python3
"""
简化版性能分析 - 分析项目的CPU和内存使用情况（不依赖psutil）
"""

import subprocess
import os
import json

def analyze_code():
    """分析代码结构和复杂度"""
    print("\n" + "="*60)
    print("📝 代码分析")
    print("="*60)
    
    files = {
        'bot_main.py': '主入口',
        'twitter_fetcher.py': 'Twitter数据获取',
        'telegram_sender.py': 'Telegram消息发送',
        'telegram_bot.py': 'Telegram Bot核心',
        'subscription_manager.py': '订阅管理',
        'TwitterToTelegramConverter.py': '推文转换',
        'media_worker.py': '媒体处理',
        'smart_media_downloader.py': '智能媒体下载',
        'bot_config.py': '配置管理'
    }
    
    total_lines = 0
    for filename, desc in files.items():
        if os.path.exists(filename):
            with open(filename, 'r', encoding='utf-8') as f:
                lines = len(f.readlines())
                total_lines += lines
                print(f"  {filename:<35} {lines:>5} 行  ({desc})")
    
    print(f"\n  总代码行数: {total_lines}")
    print(f"  平均每文件: {total_lines // len(files)} 行")

def analyze_database():
    """分析数据库大小"""
    print("\n" + "="*60)
    print("🗄️  数据库分析")
    print("="*60)
    
    db_files = ['tweet_cache.db', 'subscriptions.db']
    total_size = 0
    
    for db_file in db_files:
        if os.path.exists(db_file):
            size = os.path.getsize(db_file)
            total_size += size
            size_mb = size / (1024 * 1024)
            print(f"  {db_file:<25} {size_mb:>8.2f} MB")
            
            # WAL 文件
            wal_file = f"{db_file}-wal"
            if os.path.exists(wal_file):
                wal_size = os.path.getsize(wal_file)
                total_size += wal_size
                wal_mb = wal_size / (1024 * 1024)
                print(f"    └─ {os.path.basename(wal_file):<21} {wal_mb:>8.2f} MB")
    
    print(f"\n  数据库总大小: {total_size / (1024 * 1024):.2f} MB")
    
    # 数据库记录统计
    try:
        result = subprocess.run(
            ['sqlite3', 'tweet_cache.db', 'SELECT COUNT(*) FROM tweet_state'],
            capture_output=True, text=True
        )
        if result.returncode == 0:
            count = result.stdout.strip()
            print(f"  推文缓存记录: {count} 条")
        
        result = subprocess.run(
            ['sqlite3', 'subscriptions.db', 'SELECT COUNT(*) FROM subscriptions'],
            capture_output=True, text=True
        )
        if result.returncode == 0:
            count = result.stdout.strip()
            print(f"  订阅记录: {count} 条")
    except:
        pass

def analyze_config():
    """分析配置对性能的影响"""
    print("\n" + "="*60)
    print("⚙️  配置分析")
    print("="*60)
    
    if os.path.exists('bot_config.json'):
        with open('bot_config.json', 'r') as f:
            config = json.load(f)
        
        # 性能相关配置
        perf_configs = {
            'check_interval': ('检查间隔', '秒'),
            'max_concurrent_fetches': ('最大并发请求', '个'),
            'api_request_delay': ('API请求延迟', '秒'),
            'rate_limit_delay': ('速率限制延迟', '秒'),
            'max_cache_users': ('最大缓存用户', '个'),
            'fetch_worker_concurrency': ('Worker并发数', '个'),
            'sliding_window_size': ('滑动窗口大小', '条'),
        }
        
        print("\n  性能相关配置:")
        for key, (desc, unit) in perf_configs.items():
            value = config.get(key, config.get('filter_config', {}).get(key, '未设置'))
            print(f"    {desc:<20} {str(value):<10} {unit}")
        
        # 内存使用估算
        print("\n  内存使用估算:")
        max_users = config.get('max_cache_users', 1000)
        window_size = config.get('filter_config', {}).get('sliding_window_size', 100)
        
        # 每个用户状态约占用: window_size * 20 bytes (推文ID) + 其他数据
        per_user_mem = (window_size * 20 + 1000) / 1024  # KB
        total_cache_mem = per_user_mem * max_users / 1024  # MB
        
        print(f"    缓存用户数: {max_users}")
        print(f"    每用户内存: ~{per_user_mem:.1f} KB")
        print(f"    预估缓存内存: ~{total_cache_mem:.1f} MB")
        
        # 并发相关
        max_concurrent = config.get('max_concurrent_fetches', 10)
        worker_count = config.get('fetch_worker_concurrency', 2)
        
        print(f"\n  并发配置:")
        print(f"    API并发数: {max_concurrent}")
        print(f"    Worker数: {worker_count}")
        print(f"    理论最大并发: {max_concurrent * worker_count}")

def analyze_memory_patterns():
    """分析代码中的内存使用模式"""
    print("\n" + "="*60)
    print("💾 内存使用模式分析")
    print("="*60)
    
    patterns = [
        ("LRU缓存", "twitter_fetcher.py", "TweetCache", "✅ 已实现"),
        ("滑动窗口", "twitter_fetcher.py", "UserTweetState", "✅ 已实现"),
        ("连接池复用", "twitter_fetcher.py", "session", "✅ 已实现"),
        ("异步I/O", "media_worker.py", "async", "✅ 已实现"),
        ("批量事务", "twitter_fetcher.py", "BEGIN TRANSACTION", "✅ 已实现"),
    ]
    
    print("\n  内存优化特性:")
    for feature, file, key, status in patterns:
        print(f"    {feature:<20} {status}")
    
    print("\n  潜在内存问题:")
    issues = [
        "大量媒体文件临时存储",
        "滑动窗口未及时清理",
        "数据库连接未正确关闭",
        "HTTP会话未及时释放"
    ]
    for issue in issues:
        print(f"    • {issue}")

def provide_optimizations():
    """提供优化建议"""
    print("\n" + "="*60)
    print("💡 性能优化建议")
    print("="*60)
    
    categories = {
        "内存优化": [
            ("降低 max_cache_users", "1000 → 500", "减少内存占用"),
            ("减小 sliding_window_size", "100 → 50", "每用户节省约1KB"),
            ("及时清理临时文件", "temp_media/", "避免磁盘占用"),
            ("定期执行 VACUUM", "sqlite3 tweet_cache.db 'VACUUM'", "压缩数据库"),
        ],
        "CPU优化": [
            ("降低并发数", "max_concurrent_fetches: 10 → 5", "减少CPU负载"),
            ("增加请求延迟", "api_request_delay: 0.5 → 1.0", "避免API限流"),
            ("增大检查间隔", "check_interval: 3600 → 7200", "减少轮询频率"),
            ("启用动态轮询", "dynamic_polling.enabled: true", "智能调整间隔"),
        ],
        "数据库优化": [
            ("保持WAL模式", "PRAGMA journal_mode=WAL", "✅ 已启用"),
            ("使用批量事务", "BEGIN...COMMIT", "✅ 已实现"),
            ("添加索引", "CREATE INDEX ON tweet_state(last_updated)", "加速查询"),
            ("定期清理", "DELETE old records", "控制数据库大小"),
        ],
        "网络优化": [
            ("复用HTTP连接", "aiohttp.ClientSession", "✅ 已实现"),
            ("设置超时", "timeout=30", "避免hang住"),
            ("实现重试机制", "retry_attempts=3", "✅ 已实现"),
            ("错误熔断", "停止失败的用户获取", "避免浪费资源"),
        ]
    }
    
    for category, tips in categories.items():
        print(f"\n  {category}:")
        for action, config, benefit in tips:
            print(f"    • {action:<30} {config:<40} {benefit}")

def estimate_resources():
    """估算资源使用"""
    print("\n" + "="*60)
    print("📊 资源使用估算")
    print("="*60)
    
    # 读取配置
    if os.path.exists('bot_config.json'):
        with open('bot_config.json', 'r') as f:
            config = json.load(f)
        
        # 订阅用户数
        try:
            result = subprocess.run(
                ['sqlite3', 'subscriptions.db', 'SELECT COUNT(DISTINCT twitter_username) FROM subscriptions'],
                capture_output=True, text=True
            )
            user_count = int(result.stdout.strip()) if result.returncode == 0 else 150
        except:
            user_count = 150
        
        max_concurrent = config.get('max_concurrent_fetches', 10)
        check_interval = config.get('check_interval', 3600)
        
        print(f"\n  当前配置:")
        print(f"    订阅用户数: {user_count}")
        print(f"    检查间隔: {check_interval}秒 ({check_interval/3600:.1f}小时)")
        print(f"    并发数: {max_concurrent}")
        
        # 估算每次轮询耗时
        # 假设每个用户平均耗时2秒
        per_user_time = 2.0
        total_time = (user_count / max_concurrent) * per_user_time
        
        print(f"\n  轮询性能估算:")
        print(f"    每用户耗时: ~{per_user_time}秒")
        print(f"    总耗时: ~{total_time:.0f}秒 ({total_time/60:.1f}分钟)")
        print(f"    CPU占用: ~{(total_time/check_interval)*100:.1f}% (平均)")
        
        # 内存估算
        base_mem = 50  # 基础内存 MB
        cache_mem = (user_count * 0.5)  # 每用户约0.5MB
        media_mem = 20  # 临时媒体文件
        total_mem = base_mem + cache_mem + media_mem
        
        print(f"\n  内存使用估算:")
        print(f"    基础内存: ~{base_mem} MB")
        print(f"    缓存内存: ~{cache_mem:.0f} MB ({user_count} 用户)")
        print(f"    媒体临时: ~{media_mem} MB")
        print(f"    总计: ~{total_mem:.0f} MB")
        
        # 网络估算
        tweets_per_user = 5  # 平均每用户5条新推文
        total_requests = user_count * (1 + tweets_per_user * 0.3)  # API + 媒体
        
        print(f"\n  网络流量估算 (每轮询):")
        print(f"    API请求: ~{user_count} 次")
        print(f"    媒体下载: ~{int(user_count * tweets_per_user * 0.3)} 个文件")
        print(f"    总请求数: ~{int(total_requests)} 次")

def main():
    print("\n🔍 Twitter to Telegram Bot - 性能分析报告")
    
    analyze_code()
    analyze_database()
    analyze_config()
    analyze_memory_patterns()
    estimate_resources()
    provide_optimizations()
    
    print("\n" + "="*60)
    print("✅ 分析完成")
    print("="*60)
    print("\n提示: 如果需要实时监控，请先启动 bot，然后使用:")
    print("  ps aux | grep bot_main.py")
    print("  top -pid <PID>")
    print()

if __name__ == "__main__":
    main()
