#!/usr/bin/env python3
"""
自动更新 Telegram Bot 代码以支持代理
"""

import json
from pathlib import Path

def update_telegram_sender():
    """更新 telegram_sender.py 以支持代理"""
    
    file_path = Path("telegram_sender.py")
    if not file_path.exists():
        print(f"文件 {file_path} 不存在！")
        return False
    
    with open(file_path, 'r', encoding='utf-8') as f:
        lines = f.readlines()
    
    # 查找 Bot 初始化的位置
    updated = False
    new_lines = []
    
    for i, line in enumerate(lines):
        new_lines.append(line)
        
        # 在 Bot 初始化行后添加代理配置
        if 'Bot(token=self.config.bot_token' in line and not updated:
            # 检查是否已经有 request 参数
            if 'request=' not in line:
                # 需要修改这一行，添加代理支持
                indent = len(line) - len(line.lstrip())
                
                # 在这行之前添加代理初始化代码
                proxy_init = f"""{' ' * indent}# 配置代理（如果存在）
{' ' * indent}request = None
{' ' * indent}if hasattr(self.config, 'proxy') or self.config.get('proxy'):
{' ' * indent}    proxy_config = self.config.get('proxy', {{}})
{' ' * indent}    if proxy_config and proxy_config.get('url'):
{' ' * indent}        from telegram.request import HTTPXRequest
{' ' * indent}        import httpx
{' ' * indent}        proxy_url = proxy_config['url']
{' ' * indent}        request = HTTPXRequest(proxy=proxy_url)
{' ' * indent}        logger.info(f"使用代理: {{proxy_url}}")
{' ' * indent}
"""
                # 修改 Bot 初始化行
                new_lines[-1] = line.rstrip()
                if line.rstrip().endswith(')'):
                    new_lines[-1] = line.rstrip()[:-1] + ', request=request)\n'
                else:
                    new_lines[-1] = line.rstrip() + ', request=request'
                
                # 在修改后的行之前插入代理配置
                new_lines.insert(-1, proxy_init)
                updated = True
    
    if updated:
        with open(file_path, 'w', encoding='utf-8') as f:
            f.writelines(new_lines)
        print(f"✓ 已更新 {file_path}")
        return True
    else:
        print(f"! {file_path} 可能已经支持代理或需要手动修改")
        return False

def update_telegram_bot():
    """更新 telegram_bot.py 以支持代理"""
    
    file_path = Path("telegram_bot.py")
    if not file_path.exists():
        print(f"文件 {file_path} 不存在！")
        return False
    
    with open(file_path, 'r', encoding='utf-8') as f:
        content = f.read()
    
    # 检查是否已经导入 HTTPXRequest
    if 'from telegram.request import HTTPXRequest' in content:
        print(f"! {file_path} 可能已经支持代理")
        return False
    
    lines = content.split('\n')
    new_lines = []
    updated = False
    
    for i, line in enumerate(lines):
        new_lines.append(line)
        
        # 在 Bot 初始化的地方添加代理支持
        if 'Bot(token=self.config.bot_token)' in line and not updated:
            indent = len(line) - len(line.lstrip())
            
            # 在这行之前添加代理配置
            proxy_code = f"""{' ' * indent}# 配置代理（如果存在）
{' ' * indent}request = None
{' ' * indent}if hasattr(self.config, 'proxy') or self.config.get('proxy'):
{' ' * indent}    proxy_config = self.config.get('proxy', {{}})
{' ' * indent}    if proxy_config and proxy_config.get('url'):
{' ' * indent}        proxy_url = proxy_config['url']
{' ' * indent}        request = HTTPXRequest(proxy=proxy_url)
{' ' * indent}        logger.info(f"使用代理: {{proxy_url}}")
{' ' * indent}
"""
            # 修改 Bot 初始化行
            new_lines[-1] = line.replace(
                'Bot(token=self.config.bot_token)',
                'Bot(token=self.config.bot_token, request=request)'
            )
            
            # 在修改后的行之前插入代理配置
            new_lines.insert(-1, proxy_code)
            updated = True
    
    if updated:
        # 还需要在文件顶部添加 import
        import_added = False
        final_lines = []
        
        for line in new_lines:
            final_lines.append(line)
            if 'from telegram.request import' in line and not import_added:
                # 已经有导入，添加 HTTPXRequest
                if 'HTTPXRequest' not in line:
                    final_lines[-1] = line.rstrip() + ', HTTPXRequest\n'
                import_added = True
            elif 'from telegram' in line and not import_added:
                # 在其他 telegram 导入后添加
                final_lines.append('from telegram.request import HTTPXRequest')
                import_added = True
        
        with open(file_path, 'w', encoding='utf-8') as f:
            f.write('\n'.join(final_lines))
        print(f"✓ 已更新 {file_path}")
        return True
    else:
        print(f"! {file_path} 可能已经支持代理或需要手动修改")
        return False

def update_bot_config_py():
    """更新 bot_config.py 以支持代理配置"""
    
    file_path = Path("bot_config.py")
    if not file_path.exists():
        print(f"文件 {file_path} 不存在！")
        return False
    
    with open(file_path, 'r', encoding='utf-8') as f:
        content = f.read()
    
    # 检查是否已经有 proxy 配置
    if "'proxy'" in content or '"proxy"' in content:
        print(f"! {file_path} 可能已经有代理配置")
        return False
    
    lines = content.split('\n')
    new_lines = []
    updated = False
    
    for i, line in enumerate(lines):
        new_lines.append(line)
        
        # 在 DEFAULT_CONFIG 中添加代理配置
        if "'telegram_config':" in line and not updated:
            indent = len(line) - len(line.lstrip())
            proxy_config = f"""{' ' * indent}# 代理配置（可选）
{' ' * indent}'proxy': {{
{' ' * (indent + 4)}'type': '',  # 'http' 或 'socks5'
{' ' * (indent + 4)}'url': ''   # 代理 URL，例如 'http://127.0.0.1:7890' 或 'socks5://127.0.0.1:1080'
{' ' * indent}}},
{' ' * indent}
"""
            new_lines.insert(-1, proxy_config)
            updated = True
    
    # 添加 proxy 属性方法
    if updated:
        # 查找最后一个 @property
        last_property_index = -1
        for i in range(len(new_lines) - 1, -1, -1):
            if '@property' in new_lines[i]:
                # 找到最后一个属性定义的结束位置
                for j in range(i, len(new_lines)):
                    if j + 1 < len(new_lines) and new_lines[j + 1].strip() and not new_lines[j + 1].startswith(' '):
                        last_property_index = j
                        break
                break
        
        if last_property_index > 0:
            proxy_property = """
    @property
    def proxy(self) -> dict:
        return self.config.get('proxy', {})
"""
            new_lines.insert(last_property_index + 1, proxy_property)
    
    if updated:
        with open(file_path, 'w', encoding='utf-8') as f:
            f.write('\n'.join(new_lines))
        print(f"✓ 已更新 {file_path}")
        return True
    else:
        print(f"! {file_path} 可能已经支持代理或需要手动修改")
        return False

def check_proxy_config():
    """检查代理配置是否存在"""
    config_file = Path("bot_config.json")
    
    if not config_file.exists():
        print("配置文件不存在！请先运行 python configure_proxy.py")
        return None
    
    with open(config_file, 'r', encoding='utf-8') as f:
        config = json.load(f)
    
    if 'proxy' in config and config['proxy'].get('url'):
        return config['proxy']
    
    return None

def main():
    print("=== 更新 Telegram Bot 代码以支持代理 ===\n")
    
    # 检查代理配置
    proxy_config = check_proxy_config()
    
    if not proxy_config:
        print("未找到代理配置！")
        print("请先运行: python configure_proxy.py")
        return
    
    print(f"找到代理配置: {proxy_config['url']}\n")
    
    # 更新文件
    print("开始更新代码文件...")
    
    # 更新 bot_config.py
    update_bot_config_py()
    
    # 更新 telegram_sender.py
    update_telegram_sender()
    
    # 更新 telegram_bot.py
    update_telegram_bot()
    
    print("\n更新完成！")
    print("\n注意事项：")
    print("1. 如果使用 SOCKS5 代理，需要安装额外依赖：")
    print("   pip install httpx[socks]")
    print("\n2. 确保您的代理服务器正在运行")
    print("\n3. 现在可以重新运行您的 bot：")
    print("   python bot_main.py")

if __name__ == "__main__":
    main()
