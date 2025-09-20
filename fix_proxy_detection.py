#!/usr/bin/env python3
"""
修复 httpx 在 macOS TUN 模式下的代理检测问题
"""

import os
import subprocess
import json
from pathlib import Path

def get_system_proxy():
    """获取 macOS 系统代理设置"""
    try:
        # 获取 HTTPS 代理设置
        result = subprocess.run(
            ["networksetup", "-getwebproxy", "Wi-Fi"],
            capture_output=True,
            text=True
        )
        
        if "Enabled: Yes" in result.stdout:
            lines = result.stdout.strip().split('\n')
            server = None
            port = None
            for line in lines:
                if line.startswith("Server:"):
                    server = line.split(":")[1].strip()
                elif line.startswith("Port:"):
                    port = line.split(":")[1].strip()
            
            if server and port:
                return f"http://{server}:{port}"
        
        # 尝试获取 SOCKS 代理
        result = subprocess.run(
            ["networksetup", "-getsocksfirewallproxy", "Wi-Fi"],
            capture_output=True,
            text=True
        )
        
        if "Enabled: Yes" in result.stdout:
            lines = result.stdout.strip().split('\n')
            server = None
            port = None
            for line in lines:
                if line.startswith("Server:"):
                    server = line.split(":")[1].strip()
                elif line.startswith("Port:"):
                    port = line.split(":")[1].strip()
            
            if server and port:
                return f"socks5://{server}:{port}"
        
    except Exception as e:
        print(f"无法获取系统代理: {e}")
    
    # 检查常见的代理端口
    common_ports = [
        ("http://127.0.0.1:7890", "Clash/ClashX"),
        ("http://127.0.0.1:8001", "V2Ray"),
        ("socks5://127.0.0.1:1080", "Shadowsocks"),
        ("http://127.0.0.1:1087", "ShadowsocksX-NG"),
    ]
    
    for proxy_url, name in common_ports:
        if test_proxy(proxy_url):
            print(f"检测到 {name} 代理: {proxy_url}")
            return proxy_url
    
    return None

def test_proxy(proxy_url):
    """测试代理是否可用"""
    try:
        import httpx
        import asyncio
        
        async def test():
            try:
                async with httpx.AsyncClient(proxy=proxy_url, timeout=3) as client:
                    response = await client.get("https://api.telegram.org")
                    return response.status_code == 302
            except:
                return False
        
        return asyncio.run(test())
    except:
        return False

def patch_telegram_sender():
    """修补 telegram_sender.py 以自动检测系统代理"""
    
    file_path = Path("telegram_sender.py")
    if not file_path.exists():
        print(f"文件 {file_path} 不存在！")
        return False
    
    with open(file_path, 'r', encoding='utf-8') as f:
        content = f.read()
    
    # 检查是否已经有自动代理检测
    if 'auto_detect_proxy' in content:
        print("已经有自动代理检测代码")
        return False
    
    # 在文件开头添加导入
    imports = """import os
import subprocess
"""
    
    # 添加自动代理检测函数
    proxy_detection = '''
    def auto_detect_proxy(self):
        """自动检测系统代理"""
        # 检查环境变量
        for env in ['HTTPS_PROXY', 'https_proxy', 'HTTP_PROXY', 'http_proxy']:
            proxy = os.environ.get(env)
            if proxy:
                logger.info(f"使用环境变量代理 {env}: {proxy}")
                return proxy
        
        # 在 macOS 上检测 TUN 模式代理
        if sys.platform == "darwin":
            # 检查常见的代理端口
            import socket
            common_ports = [
                ("http://127.0.0.1:7890", 7890),  # Clash
                ("http://127.0.0.1:8001", 8001),  # V2Ray
                ("http://127.0.0.1:1087", 1087),  # ShadowsocksX-NG
            ]
            
            for proxy_url, port in common_ports:
                try:
                    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
                    sock.settimeout(0.5)
                    result = sock.connect_ex(('127.0.0.1', port))
                    sock.close()
                    if result == 0:
                        logger.info(f"检测到代理端口 {port} 开启，使用 {proxy_url}")
                        return proxy_url
                except:
                    continue
        
        return None
'''
    
    lines = content.split('\n')
    new_lines = []
    modified = False
    
    for i, line in enumerate(lines):
        new_lines.append(line)
        
        # 在 __init__ 方法后添加自动检测函数
        if 'def __init__(self, config):' in line and not modified:
            # 找到该方法的结束位置
            indent_count = len(line) - len(line.lstrip())
            for j in range(i + 1, len(lines)):
                new_lines.append(lines[j])
                if lines[j].strip() and not lines[j].startswith(' ' * (indent_count + 4)):
                    # 找到了下一个方法，在这里插入
                    new_lines.insert(-1, proxy_detection)
                    modified = True
                    break
    
    # 修改 Bot 初始化代码
    final_lines = []
    for line in new_lines:
        if 'self.bot = Bot(token=self.config.bot_token)' in line:
            indent = len(line) - len(line.lstrip())
            new_init = f"""{' ' * indent}# 自动检测代理
{' ' * indent}request = None
{' ' * indent}proxy_url = self.auto_detect_proxy()
{' ' * indent}if not proxy_url and hasattr(self.config, 'proxy'):
{' ' * indent}    proxy_config = self.config.get('proxy', {{}})
{' ' * indent}    if proxy_config and proxy_config.get('url'):
{' ' * indent}        proxy_url = proxy_config['url']
{' ' * indent}
{' ' * indent}if proxy_url:
{' ' * indent}    from telegram.request import HTTPXRequest
{' ' * indent}    request = HTTPXRequest(proxy=proxy_url)
{' ' * indent}    logger.info(f"使用代理: {{proxy_url}}")
{' ' * indent}
{' ' * indent}self.bot = Bot(token=self.config.bot_token, request=request)"""
            final_lines.append(new_init)
        else:
            final_lines.append(line)
    
    # 添加 sys 导入
    if 'import sys' not in '\n'.join(final_lines):
        for i, line in enumerate(final_lines):
            if line.startswith('import'):
                final_lines.insert(i+1, 'import sys')
                break
    
    with open(file_path, 'w', encoding='utf-8') as f:
        f.write('\n'.join(final_lines))
    
    print(f"✓ 已修补 {file_path}")
    return True

def set_environment_variables():
    """设置环境变量以确保 httpx 使用代理"""
    
    proxy = get_system_proxy()
    if proxy:
        print(f"\n检测到代理: {proxy}")
        print("\n请在运行 bot 时使用以下命令：")
        print(f"export HTTPS_PROXY={proxy}")
        print(f"export HTTP_PROXY={proxy}")
        print("python bot_main.py")
        
        # 创建启动脚本
        with open("start_bot_with_proxy.sh", "w") as f:
            f.write(f"""#!/bin/bash
# 自动设置代理并启动 Bot

export HTTPS_PROXY={proxy}
export HTTP_PROXY={proxy}
export ALL_PROXY={proxy}

echo "使用代理: $HTTPS_PROXY"
echo "启动 Telegram Bot..."

./venv/bin/python bot_main.py
""")
        
        os.chmod("start_bot_with_proxy.sh", 0o755)
        print("\n或者直接运行启动脚本：")
        print("./start_bot_with_proxy.sh")
    else:
        print("未检测到可用的代理")

def main():
    print("=== 修复 TUN 模式下的代理问题 ===\n")
    
    # 1. 检测系统代理
    proxy = get_system_proxy()
    
    if proxy:
        print(f"✓ 检测到系统代理: {proxy}\n")
        
        # 2. 更新配置文件
        config_file = Path("bot_config.json")
        if config_file.exists():
            with open(config_file, 'r', encoding='utf-8') as f:
                config = json.load(f)
            
            if not config.get('proxy') or not config['proxy'].get('url'):
                config['proxy'] = {
                    'type': 'http' if proxy.startswith('http') else 'socks5',
                    'url': proxy
                }
                
                with open(config_file, 'w', encoding='utf-8') as f:
                    json.dump(config, f, indent=2, ensure_ascii=False)
                
                print(f"✓ 已更新 bot_config.json 配置文件\n")
        
        # 3. 修补代码
        patch_telegram_sender()
        
        # 4. 设置环境变量
        set_environment_variables()
    else:
        print("✗ 未检测到系统代理")
        print("\n可能的原因：")
        print("1. TUN 模式未正确开启")
        print("2. 代理软件未运行")
        print("3. 使用的是非标准端口")
        print("\n您可以手动设置环境变量：")
        print("export HTTPS_PROXY=http://127.0.0.1:7890  # 根据您的实际代理端口")
        print("export HTTP_PROXY=http://127.0.0.1:7890")

if __name__ == "__main__":
    main()
