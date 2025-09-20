#!/usr/bin/env python3
"""
Telegram Bot 代理配置脚本
用于解决 httpx.ConnectError 连接错误
"""

import json
import os
from pathlib import Path

def add_proxy_to_config():
    """添加代理配置到 bot_config.json"""
    
    config_file = Path("bot_config.json")
    
    # 读取现有配置
    if config_file.exists():
        with open(config_file, 'r', encoding='utf-8') as f:
            config = json.load(f)
    else:
        print("配置文件不存在！")
        return
    
    # 添加代理配置
    print("\n=== Telegram Bot 代理配置 ===\n")
    print("由于网络限制，您需要配置代理才能连接到 Telegram API")
    print("\n请选择代理类型：")
    print("1. HTTP/HTTPS 代理")
    print("2. SOCKS5 代理")
    print("3. 不使用代理（如果您已经使用了系统代理或VPN）")
    
    choice = input("\n请输入选择 (1/2/3): ").strip()
    
    if choice == "1":
        proxy_host = input("请输入 HTTP 代理地址 (例如: 127.0.0.1): ").strip()
        proxy_port = input("请输入 HTTP 代理端口 (例如: 7890): ").strip()
        proxy_user = input("代理用户名（没有则直接回车）: ").strip()
        proxy_pass = input("代理密码（没有则直接回车）: ").strip()
        
        if proxy_user and proxy_pass:
            proxy_url = f"http://{proxy_user}:{proxy_pass}@{proxy_host}:{proxy_port}"
        else:
            proxy_url = f"http://{proxy_host}:{proxy_port}"
        
        config['proxy'] = {
            'type': 'http',
            'url': proxy_url
        }
        
    elif choice == "2":
        proxy_host = input("请输入 SOCKS5 代理地址 (例如: 127.0.0.1): ").strip()
        proxy_port = input("请输入 SOCKS5 代理端口 (例如: 1080): ").strip()
        proxy_user = input("代理用户名（没有则直接回车）: ").strip()
        proxy_pass = input("代理密码（没有则直接回车）: ").strip()
        
        if proxy_user and proxy_pass:
            proxy_url = f"socks5://{proxy_user}:{proxy_pass}@{proxy_host}:{proxy_port}"
        else:
            proxy_url = f"socks5://{proxy_host}:{proxy_port}"
        
        config['proxy'] = {
            'type': 'socks5',
            'url': proxy_url
        }
        
    else:
        print("\n不配置代理。请确保您的系统已经配置了可以访问 Telegram 的网络环境。")
        if 'proxy' in config:
            del config['proxy']
    
    # 保存配置
    with open(config_file, 'w', encoding='utf-8') as f:
        json.dump(config, f, indent=2, ensure_ascii=False)
    
    print(f"\n配置已保存到 {config_file}")
    
    if choice in ["1", "2"]:
        print(f"代理配置: {config['proxy']['url']}")
        print("\n注意：您需要修改 telegram_sender.py 和 telegram_bot.py 来使用代理")
        print("请运行: python update_bot_proxy.py 来自动更新代码")

if __name__ == "__main__":
    add_proxy_to_config()
