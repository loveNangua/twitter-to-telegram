#!/usr/bin/env python3
"""
设置用户轮询索引脚本
用于设置从特定用户开始轮询
"""

import sys
import sqlite3
import json
from pathlib import Path
from bot_config import BotConfig
from subscription_manager import SubscriptionManager

def set_rotation_index_to_user(target_username: str):
    """设置轮询索引到指定用户"""
    try:
        # 加载配置
        config = BotConfig("bot_config.json")
        
        # 获取订阅管理器
        subscription_manager = SubscriptionManager(config.subscriptions_file)
        
        # 获取所有订阅用户
        all_users = list(subscription_manager.get_all_subscribed_users())
        
        if not all_users:
            print("❌ 没有找到任何订阅用户")
            return False
        
        print(f"📋 总共有 {len(all_users)} 个订阅用户")
        
        # 查找目标用户的索引
        target_index = None
        for i, username in enumerate(all_users):
            if username.lower() == target_username.lower():
                target_index = i
                break
        
        if target_index is None:
            print(f"❌ 未找到用户 '{target_username}' 在订阅列表中")
            print(f"📋 当前订阅用户: {', '.join(all_users)}")
            return False
        
        print(f"✅ 找到用户 '{target_username}' 在索引位置 {target_index}")
        
        # 保存轮询索引
        cache_file = Path(config.tweet_cache_file)
        use_sqlite = cache_file.suffix.lower() in {'.db', '.sqlite', '.sqlite3'}
        
        if use_sqlite:
            # 保存到SQLite数据库
            conn = sqlite3.connect(cache_file)
            
            # 确保system_state表存在
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS system_state (
                    key TEXT PRIMARY KEY,
                    value TEXT NOT NULL
                )
                """
            )
            
            # 保存索引
            conn.execute(
                "INSERT OR REPLACE INTO system_state (key, value) VALUES (?, ?)",
                ('user_rotation_index', str(target_index))
            )
            conn.commit()
            conn.close()
            print(f"✅ 轮询索引已保存到SQLite数据库: {target_index}")
        else:
            # 保存到JSON文件
            rotation_file = Path("user_rotation.json")
            data = {'user_rotation_index': target_index}
            with open(rotation_file, 'w', encoding='utf-8') as f:
                json.dump(data, f, ensure_ascii=False, indent=2)
            print(f"✅ 轮询索引已保存到JSON文件: {target_index}")
        
        print(f"🔄 下次重启时将从用户 '{target_username}' 开始轮询")
        
        # 显示接下来5个用户
        next_users = []
        for i in range(5):
            next_index = (target_index + i) % len(all_users)
            next_users.append(all_users[next_index])
        
        print(f"📋 接下来将轮询: {', '.join(next_users)}")
        
        return True
        
    except Exception as e:
        print(f"❌ 设置轮询索引失败: {e}")
        return False

def main():
    if len(sys.argv) != 2:
        print("用法: python set_rotation_index.py <用户名>")
        print("示例: python set_rotation_index.py Jing552500")
        sys.exit(1)
    
    target_username = sys.argv[1].replace('@', '').strip()
    
    print(f"🎯 设置轮询从用户 '{target_username}' 开始...")
    
    success = set_rotation_index_to_user(target_username)
    
    if success:
        print("✅ 设置完成！")
        sys.exit(0)
    else:
        print("❌ 设置失败！")
        sys.exit(1)

if __name__ == "__main__":
    main()
