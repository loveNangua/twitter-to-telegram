#!/usr/bin/env python3
"""
内存泄露分析脚本 - Twitter to Telegram Bot
分析可能的内存泄露问题
"""

import asyncio
import gc
import sys
import psutil
import tracemalloc
import time
import logging
from typing import Dict, List
import weakref
import os

# 添加项目路径
sys.path.insert(0, '/Users/jiangzeyi/PycharmProjects/twitter-to-telegram')

try:
    from bot_config import BotConfig
    from subscription_manager import SubscriptionManager
    from twitter_fetcher import TwitterFetcher, TweetScheduler
    from telegram_bot import TwitterSubscriptionBot
    from telegram_sender import TelegramSender
    from TwitterToTelegramConverter import TwitterToTelegramConverter
except ImportError as e:
    print(f"导入错误: {e}")
    sys.exit(1)

# 设置日志
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

class MemoryAnalyzer:
    """内存分析器"""
    
    def __init__(self):
        self.process = psutil.Process(os.getpid())
        self.initial_memory = None
        self.snapshots = []
        self.objects_tracker = weakref.WeakSet()
        
    def start_analysis(self):
        """开始内存分析"""
        # 启动内存跟踪
        tracemalloc.start()
        
        # 记录初始内存
        self.initial_memory = self.process.memory_info().rss / 1024 / 1024  # MB
        logger.info(f"初始内存使用: {self.initial_memory:.2f} MB")
        
    def take_snapshot(self, label: str = ""):
        """拍摄内存快照"""
        current_memory = self.process.memory_info().rss / 1024 / 1024  # MB
        snapshot = tracemalloc.take_snapshot()
        
        self.snapshots.append({
            'label': label,
            'memory_mb': current_memory,
            'snapshot': snapshot,
            'timestamp': time.time()
        })
        
        logger.info(f"快照 [{label}]: {current_memory:.2f} MB (+{current_memory - self.initial_memory:.2f} MB)")
        
    def analyze_memory_growth(self):
        """分析内存增长"""
        if len(self.snapshots) < 2:
            return
        
        logger.info("\n=== 内存增长分析 ===")
        
        first = self.snapshots[0]
        last = self.snapshots[-1]
        
        # 总体内存增长
        total_growth = last['memory_mb'] - first['memory_mb']
        logger.info(f"总内存增长: {total_growth:.2f} MB")
        
        # 各阶段内存增长
        for i in range(1, len(self.snapshots)):
            prev = self.snapshots[i-1]
            curr = self.snapshots[i]
            growth = curr['memory_mb'] - prev['memory_mb']
            logger.info(f"{prev['label']} -> {curr['label']}: {growth:.2f} MB")
        
        # 比较快照找出内存泄露
        if len(self.snapshots) >= 2:
            snapshot1 = self.snapshots[0]['snapshot']
            snapshot2 = self.snapshots[-1]['snapshot']
            
            top_stats = snapshot2.compare_to(snapshot1, 'lineno')
            logger.info(f"\n前10个内存增长最多的位置:")
            
            for index, stat in enumerate(top_stats[:10], 1):
                logger.info(f"{index}. {stat}")
    
    def check_object_references(self):
        """检查对象引用"""
        logger.info(f"\n=== 对象引用分析 ===")
        
        # 检查垃圾收集
        collected = gc.collect()
        logger.info(f"垃圾回收清理了 {collected} 个对象")
        
        # 统计对象类型
        object_counts = {}
        for obj in gc.get_objects():
            obj_type = type(obj).__name__
            object_counts[obj_type] = object_counts.get(obj_type, 0) + 1
        
        # 显示前10个最多的对象类型
        sorted_counts = sorted(object_counts.items(), key=lambda x: x[1], reverse=True)
        logger.info("前10个最多的对象类型:")
        for obj_type, count in sorted_counts[:10]:
            logger.info(f"  {obj_type}: {count}")

async def test_memory_usage():
    """测试内存使用情况"""
    analyzer = MemoryAnalyzer()
    analyzer.start_analysis()
    
    # 初始快照
    analyzer.take_snapshot("初始状态")
    
    try:
        # 测试配置加载
        config = BotConfig("bot_config.json")
        analyzer.take_snapshot("加载配置")
        
        # 测试订阅管理器
        sub_manager = SubscriptionManager("subscriptions.json")
        analyzer.take_snapshot("创建订阅管理器")
        
        # 添加一些测试订阅
        sub_manager.add_subscriptions("test_chat", ["user1", "user2", "user3"])
        analyzer.take_snapshot("添加订阅")
        
        # 测试Twitter获取器
        twitter_fetcher = TwitterFetcher(config)
        analyzer.take_snapshot("创建Twitter获取器")
        
        # 测试推文缓存操作
        for i in range(10):
            state = twitter_fetcher.cache.get_user_state(f"test_user_{i}")
            state.add_content_id(f"tweet_{i}_123456")
        analyzer.take_snapshot("缓存操作")
        
        # 测试Telegram发送器
        sender = TelegramSender(config)
        analyzer.take_snapshot("创建Telegram发送器")
        
        # 测试转换器
        converter = TwitterToTelegramConverter(max_video_size_mb=50)
        analyzer.take_snapshot("创建转换器")
        
        # 模拟一些数据处理
        test_tweet = {
            "id": "123456789",
            "text": "这是一条测试推文 #测试",
            "user": {"screenName": "test_user"},
            "mediaEntities": []
        }
        
        # 批量转换测试
        for i in range(100):
            result = converter.convert(test_tweet)
            # 故意不清理，看是否有内存泄露
        analyzer.take_snapshot("批量转换测试")
        
        # 测试异步资源
        async with sender:
            analyzer.take_snapshot("异步上下文管理器")
        
        # 强制垃圾回收
        gc.collect()
        analyzer.take_snapshot("垃圾回收后")
        
        # 再次创建和销毁对象
        for i in range(10):
            temp_converter = TwitterToTelegramConverter()
            temp_sub_manager = SubscriptionManager(":memory:")  # SQLite内存数据库
            del temp_converter, temp_sub_manager
        
        gc.collect()
        analyzer.take_snapshot("重复创建销毁对象后")
        
    except Exception as e:
        logger.error(f"测试过程中发生错误: {e}")
        analyzer.take_snapshot(f"错误: {str(e)[:50]}")
    
    # 分析结果
    analyzer.analyze_memory_growth()
    analyzer.check_object_references()

def check_async_resource_leaks():
    """检查异步资源泄露"""
    logger.info("\n=== 异步资源泄露检查 ===")
    
    # 检查是否有未关闭的事件循环
    try:
        loop = asyncio.get_running_loop()
        logger.info(f"当前事件循环: {loop}")
        
        # 检查未完成的任务
        tasks = asyncio.all_tasks(loop)
        logger.info(f"当前任务数: {len(tasks)}")
        
        for task in tasks:
            if not task.done():
                logger.info(f"未完成的任务: {task}")
                
    except RuntimeError:
        logger.info("没有运行中的事件循环")

def analyze_file_handles():
    """分析文件句柄使用情况"""
    logger.info("\n=== 文件句柄分析 ===")
    
    process = psutil.Process()
    
    try:
        # 获取打开的文件
        open_files = process.open_files()
        logger.info(f"打开的文件数: {len(open_files)}")
        
        for file_info in open_files[:10]:  # 显示前10个
            logger.info(f"  {file_info.path} (FD: {file_info.fd})")
            
        # 获取网络连接
        connections = process.connections()
        logger.info(f"网络连接数: {len(connections)}")
        
        connection_types = {}
        for conn in connections:
            conn_type = f"{conn.type.name}_{conn.status}"
            connection_types[conn_type] = connection_types.get(conn_type, 0) + 1
        
        for conn_type, count in connection_types.items():
            logger.info(f"  {conn_type}: {count}")
            
    except (psutil.AccessDenied, psutil.NoSuchProcess):
        logger.warning("无法访问进程信息")

def main():
    """主函数"""
    logger.info("开始内存泄露分析...")
    logger.info(f"Python版本: {sys.version}")
    logger.info(f"进程ID: {os.getpid()}")
    
    # 分析文件句柄
    analyze_file_handles()
    
    # 运行内存测试
    asyncio.run(test_memory_usage())
    
    # 检查异步资源
    check_async_resource_leaks()
    
    # 最终文件句柄检查
    analyze_file_handles()
    
    logger.info("内存分析完成")

if __name__ == "__main__":
    main()