#!/usr/bin/env python3
"""
检查当前轮询索引脚本
"""

import sqlite3
import json
from pathlib import Path
from bot_config import BotConfig
from subscription_manager import SubscriptionManager

def check_current_rotation_index():
    """检查当前轮询索引"""
    try:
        # 加载配置
        config = BotConfig("bot_config.json")
        
        # 获取订阅管理器
        subscription_manager = SubscriptionManager(config.subscriptions_file)
        
        # 获取所有订阅用户
        all_users = list(subscription_manager.get_all_subscribed_users())
        
        if not all_users:
            print("❌ 没有找到任何订阅用户")
            return
        
        print(f"📋 总共有 {len(all_users)} 个订阅用户")
        
        # 读取当前轮询索引
        cache_file = Path(config.tweet_cache_file)
        use_sqlite = cache_file.suffix.lower() in {'.db', '.sqlite', '.sqlite3'}
        
        current_index = 0  # 默认值
        
        if use_sqlite and cache_file.exists():
            # 从SQLite数据库读取
            conn = sqlite3.connect(cache_file)
            cursor = conn.cursor()
            cursor.execute("SELECT value FROM system_state WHERE key = 'user_rotation_index'")
            result = cursor.fetchone()
            if result:
                current_index = int(result[0])
            conn.close()
        else:
            # 从JSON文件读取
            rotation_file = Path("user_rotation.json")
            if rotation_file.exists():
                with open(rotation_file, 'r', encoding='utf-8') as f:
                    data = json.load(f)
                    current_index = data.get('user_rotation_index', 0)
        
        # 确保索引在有效范围内
        if current_index >= len(all_users):
            current_index = 0
        
        current_user = all_users[current_index]
        
        print(f"🎯 当前轮询索引: {current_index}")
        print(f"👤 当前用户: {current_user}")
        
        # 显示接下来5个用户
        print(f"\n📋 下次轮询将检查的用户:")
        for i in range(5):
            next_index = (current_index + i) % len(all_users)
            next_user = all_users[next_index]
            status = "✅ 当前" if i == 0 else f"  {i+1}."
            print(f"{status} {next_user} (索引 {next_index})")
        
        return True
        
    except Exception as e:
        print(f"❌ 检查轮询索引失败: {e}")
        return False

if __name__ == "__main__":
    print("🔍 检查当前轮询索引...")
    check_current_rotation_index()
