#!/usr/bin/env python3
"""
性能分析工具 - 分析 bot_main 的 CPU 和内存使用情况
"""

import psutil
import time
import os
import sys
import subprocess
from datetime import datetime

def get_bot_processes():
    """获取所有相关的 bot 进程"""
    processes = []
    for proc in psutil.process_iter(['pid', 'name', 'cmdline', 'create_time']):
        try:
            cmdline = proc.info['cmdline']
            if cmdline and 'bot_main.py' in ' '.join(cmdline):
                processes.append(proc)
        except (psutil.NoSuchProcess, psutil.AccessDenied):
            continue
    return processes

def format_bytes(bytes_val):
    """格式化字节为可读格式"""
    for unit in ['B', 'KB', 'MB', 'GB']:
        if bytes_val < 1024.0:
            return f"{bytes_val:.2f} {unit}"
        bytes_val /= 1024.0
    return f"{bytes_val:.2f} TB"

def analyze_memory():
    """分析系统内存使用"""
    mem = psutil.virtual_memory()
    print("\n" + "="*60)
    print("💾 系统内存状态")
    print("="*60)
    print(f"总内存:      {format_bytes(mem.total)}")
    print(f"已使用:      {format_bytes(mem.used)} ({mem.percent:.1f}%)")
    print(f"可用:        {format_bytes(mem.available)}")
    print(f"空闲:        {format_bytes(mem.free)}")

def analyze_process(proc):
    """分析单个进程的资源使用"""
    try:
        # 基本信息
        pid = proc.pid
        name = proc.name()
        create_time = datetime.fromtimestamp(proc.create_time()).strftime('%Y-%m-%d %H:%M:%S')
        
        # CPU 使用率（需要采样一段时间）
        cpu_percent = proc.cpu_percent(interval=1.0)
        
        # 内存信息
        mem_info = proc.memory_info()
        mem_percent = proc.memory_percent()
        
        # 线程数
        num_threads = proc.num_threads()
        
        # 打开的文件描述符
        try:
            open_files = len(proc.open_files())
        except (psutil.AccessDenied, AttributeError):
            open_files = 0
        
        # 连接数
        try:
            connections = len(proc.connections())
        except (psutil.AccessDenied, AttributeError):
            connections = 0
        
        print(f"\n{'='*60}")
        print(f"🔍 进程分析: {name} (PID: {pid})")
        print(f"{'='*60}")
        print(f"启动时间:    {create_time}")
        print(f"运行时长:    {format_time(time.time() - proc.create_time())}")
        print(f"\n📊 资源使用:")
        print(f"  CPU:       {cpu_percent:.1f}%")
        print(f"  内存:      {format_bytes(mem_info.rss)} ({mem_percent:.2f}%)")
        print(f"  虚拟内存:  {format_bytes(mem_info.vms)}")
        print(f"\n🔧 系统资源:")
        print(f"  线程数:    {num_threads}")
        print(f"  文件描述符: {open_files}")
        print(f"  网络连接:  {connections}")
        
        # 详细内存信息
        try:
            mem_maps = proc.memory_maps(grouped=True)
            total_shared = sum(m.shared for m in mem_maps)
            print(f"\n💾 详细内存:")
            print(f"  RSS:       {format_bytes(mem_info.rss)}")
            print(f"  VMS:       {format_bytes(mem_info.vms)}")
            print(f"  共享内存:  {format_bytes(total_shared)}")
            print(f"  私有内存:  {format_bytes(mem_info.rss - total_shared)}")
        except (psutil.AccessDenied, AttributeError):
            pass
        
        return {
            'pid': pid,
            'cpu_percent': cpu_percent,
            'mem_rss': mem_info.rss,
            'mem_percent': mem_percent,
            'threads': num_threads,
            'files': open_files,
            'connections': connections
        }
        
    except (psutil.NoSuchProcess, psutil.AccessDenied) as e:
        print(f"❌ 无法分析进程: {e}")
        return None

def format_time(seconds):
    """格式化时间"""
    hours = int(seconds // 3600)
    minutes = int((seconds % 3600) // 60)
    secs = int(seconds % 60)
    
    if hours > 0:
        return f"{hours}小时 {minutes}分钟 {secs}秒"
    elif minutes > 0:
        return f"{minutes}分钟 {secs}秒"
    else:
        return f"{secs}秒"

def analyze_code_complexity():
    """分析代码复杂度和潜在的性能问题"""
    print(f"\n{'='*60}")
    print("📝 代码分析")
    print(f"{'='*60}")
    
    files_to_analyze = [
        'bot_main.py',
        'twitter_fetcher.py',
        'telegram_sender.py',
        'subscription_manager.py',
        'media_worker.py'
    ]
    
    total_lines = 0
    for filename in files_to_analyze:
        if os.path.exists(filename):
            with open(filename, 'r', encoding='utf-8') as f:
                lines = len(f.readlines())
                total_lines += lines
                print(f"  {filename:<30} {lines:>5} 行")
    
    print(f"\n  总代码行数: {total_lines}")

def analyze_database():
    """分析数据库大小和性能"""
    print(f"\n{'='*60}")
    print("🗄️  数据库分析")
    print(f"{'='*60}")
    
    db_files = ['tweet_cache.db', 'subscriptions.db']
    total_size = 0
    
    for db_file in db_files:
        if os.path.exists(db_file):
            size = os.path.getsize(db_file)
            total_size += size
            print(f"  {db_file:<25} {format_bytes(size)}")
            
            # WAL 文件
            wal_file = f"{db_file}-wal"
            if os.path.exists(wal_file):
                wal_size = os.path.getsize(wal_file)
                total_size += wal_size
                print(f"    └─ {os.path.basename(wal_file):<21} {format_bytes(wal_size)}")
    
    print(f"\n  数据库总大小: {format_bytes(total_size)}")

def monitor_realtime(duration=60):
    """实时监控进程资源使用"""
    print(f"\n{'='*60}")
    print(f"📈 实时监控 ({duration}秒)")
    print(f"{'='*60}\n")
    
    processes = get_bot_processes()
    if not processes:
        print("❌ 未找到运行中的 bot 进程")
        return
    
    proc = processes[0]
    print(f"监控进程: {proc.name()} (PID: {proc.pid})")
    print(f"\n{'时间':<12} {'CPU%':<8} {'内存(MB)':<12} {'线程':<8}")
    print("-" * 50)
    
    start_time = time.time()
    samples = []
    
    try:
        while time.time() - start_time < duration:
            try:
                timestamp = datetime.now().strftime('%H:%M:%S')
                cpu = proc.cpu_percent(interval=1.0)
                mem_mb = proc.memory_info().rss / (1024 * 1024)
                threads = proc.num_threads()
                
                print(f"{timestamp:<12} {cpu:<8.1f} {mem_mb:<12.2f} {threads:<8}")
                
                samples.append({
                    'cpu': cpu,
                    'mem': mem_mb,
                    'threads': threads
                })
                
            except (psutil.NoSuchProcess, psutil.AccessDenied):
                print("❌ 进程已终止")
                break
    
    except KeyboardInterrupt:
        print("\n\n⚠️  监控已停止")
    
    # 统计信息
    if samples:
        print(f"\n{'='*60}")
        print("📊 统计摘要")
        print(f"{'='*60}")
        
        avg_cpu = sum(s['cpu'] for s in samples) / len(samples)
        avg_mem = sum(s['mem'] for s in samples) / len(samples)
        max_cpu = max(s['cpu'] for s in samples)
        max_mem = max(s['mem'] for s in samples)
        
        print(f"CPU 使用率:")
        print(f"  平均: {avg_cpu:.1f}%")
        print(f"  峰值: {max_cpu:.1f}%")
        print(f"\n内存使用:")
        print(f"  平均: {avg_mem:.2f} MB")
        print(f"  峰值: {max_mem:.2f} MB")

def suggest_optimizations():
    """提供优化建议"""
    print(f"\n{'='*60}")
    print("💡 优化建议")
    print(f"{'='*60}")
    
    suggestions = [
        ("内存优化", [
            "使用 LRU 缓存限制内存中的用户数量 (max_cache_users)",
            "定期清理过期的滑动窗口数据",
            "及时关闭不使用的 HTTP 会话",
            "使用生成器而非列表处理大量数据"
        ]),
        ("CPU优化", [
            "降低并发获取数 (max_concurrent_fetches: 5-10)",
            "增加 API 请求延迟 (api_request_delay: 0.5-1.0)",
            "优化媒体下载，使用异步 I/O",
            "减少不必要的数据库查询"
        ]),
        ("数据库优化", [
            "使用 WAL 模式减少锁定 (已启用 ✅)",
            "批量事务减少提交次数 (已实现 ✅)",
            "定期执行 VACUUM 清理数据库",
            "添加合适的索引加速查询"
        ]),
        ("网络优化", [
            "复用 HTTP 连接池",
            "设置合理的超时时间",
            "使用请求队列限制并发",
            "实现智能重试机制"
        ])
    ]
    
    for category, tips in suggestions:
        print(f"\n{category}:")
        for tip in tips:
            print(f"  • {tip}")

def main():
    print("\n🔍 Twitter to Telegram Bot - 性能分析工具")
    
    # 系统内存
    analyze_memory()
    
    # 查找运行中的进程
    processes = get_bot_processes()
    
    if processes:
        print(f"\n✅ 找到 {len(processes)} 个运行中的 bot 进程")
        for proc in processes:
            analyze_process(proc)
    else:
        print(f"\n⚠️  未找到运行中的 bot 进程")
        print("提示: 先运行 'python bot_main.py' 启动 bot")
    
    # 代码分析
    analyze_code_complexity()
    
    # 数据库分析
    analyze_database()
    
    # 优化建议
    suggest_optimizations()
    
    # 询问是否实时监控
    if processes:
        print(f"\n{'='*60}")
        response = input("是否进行实时监控? (y/N): ").strip().lower()
        if response == 'y':
            duration = input("监控时长(秒，默认60): ").strip()
            duration = int(duration) if duration.isdigit() else 60
            monitor_realtime(duration)

if __name__ == "__main__":
    main()
