#!/usr/bin/env python3
"""
Twitter to Telegram Bot 快速启动脚本

使用方法:
    python start_bot.py
"""

import subprocess
import sys
import os
from pathlib import Path

def check_requirements():
    """检查依赖是否安装"""
    try:
        import telegram
        import aiohttp
        import aiofiles
        return True
    except ImportError as e:
        print(f"❌ 缺少依赖: {e}")
        print("请运行: pip install -r requirements.txt")
        return False

def check_config():
    """检查配置文件"""
    config_file = Path("bot_config.json")
    if not config_file.exists():
        print("❌ 配置文件不存在")
        print("请运行: python bot_main.py --setup")
        return False
    return True

def main():
    """主函数"""
    print("🤖 Twitter to Telegram Bot 启动器")
    print("=" * 50)
    
    # 检查依赖
    print("📦 检查依赖...")
    if not check_requirements():
        sys.exit(1)
    print("✅ 依赖检查通过")
    
    # 检查配置
    print("🔧 检查配置...")
    if not check_config():
        setup = input("是否现在配置？(y/N): ").lower().strip() == 'y'
        if setup:
            subprocess.run([sys.executable, "bot_main.py", "--setup"])
            if not check_config():
                sys.exit(1)
        else:
            sys.exit(1)
    print("✅ 配置检查通过")
    
    # 测试连接
    print("🔗 测试Bot连接...")
    result = subprocess.run([sys.executable, "bot_main.py", "--test-connection"], 
                          capture_output=True, text=True)
    if result.returncode != 0:
        print("❌ Bot连接测试失败")
        print(result.stdout)
        print(result.stderr)
        sys.exit(1)
    print("✅ Bot连接测试通过")
    
    # 启动Bot
    print("🚀 启动Bot...")
    print("=" * 50)
    
    try:
        subprocess.run([sys.executable, "bot_main.py"])
    except KeyboardInterrupt:
        print("\n👋 Bot已停止")

if __name__ == "__main__":
    main()
