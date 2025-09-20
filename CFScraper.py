#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
最终简化版：fetch_user直接返回解析后的JSON或None
"""
import os
import time
import json
import atexit
import warnings
from DrissionPage import ChromiumPage, ChromiumOptions
from typing import Optional, Dict, List, Union

# 抑制urllib3警告
warnings.filterwarnings('ignore', category=UserWarning, module='urllib3')


class _GlobalBrowser:
    page = None


class CFScraper:
    BASE_URL = 'https://www.sotwe.com/api/v3/user/'

    def __init__(self):
        if _GlobalBrowser.page is None:
            print("初始化浏览器...")
            _GlobalBrowser.page = self._setup_browser()
            print("浏览器启动完成。")
        self.page = _GlobalBrowser.page

    def _find_turnstile_patch(self):
        # 搜索多个可能的插件路径
        for d in ["turnstilePatch", "./turnstilePatch", "CDP-bug-MouseEvent-.screenX-.screenY-patcher",
                  "turnstile-patch", "plugins/turnstilePatch", "extensions/turnstilePatch"]:
            if os.path.isdir(d) and os.path.isfile(os.path.join(d, "manifest.json")):
                return os.path.abspath(d)
        return None

    def _setup_browser(self):
        """设置Chrome浏览器配置，解决Chrome闪退问题"""
        # 首先尝试连接到现有的Chrome调试实例
        try:
            from DrissionPage._functions import browser
            # 查找现有的Chrome调试实例
            existing_browsers = []
            for port in range(9222, 9242):  # 检查常用的Chrome调试端口
                try:
                    import requests
                    response = requests.get(f'http://127.0.0.1:{port}/json', timeout=1)
                    if response.status_code == 200:
                        existing_browsers.append(f'127.0.0.1:{port}')
                        print(f"发现现有Chrome调试实例: {port}")
                except:
                    pass
            
            if existing_browsers:
                print(f"连接到现有Chrome实例: {existing_browsers[0]}")
                return ChromiumPage(existing_browsers[0])
        except Exception as e:
            print(f"无法连接现有Chrome实例: {e}")
        
        # 如果没有现有实例，创建新的Chrome实例
        print("创建新的Chrome实例...")
        co = ChromiumOptions()
        
        # 设置Chrome正确路径
        chrome_path = '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome'
        if os.path.exists(chrome_path):
            co.set_browser_path(chrome_path)
            print(f"Chrome路径设置为: {chrome_path}")
        else:
            print(f"警告: Chrome路径不存在: {chrome_path}")
        
        # 创建独立的用户数据目录
        import tempfile
        import uuid
        user_data_dir = os.path.join(tempfile.gettempdir(), f'chrome_data_{uuid.uuid4().hex[:8]}')
        os.makedirs(user_data_dir, exist_ok=True)
        co.set_user_data_path(user_data_dir)
        
        # 基础配置
        co.set_argument('--no-sandbox')
        co.set_argument('--disable-dev-shm-usage')
        co.set_argument('--disable-gpu')
        co.set_argument('--disable-web-security')
        co.set_argument('--disable-features=VizDisplayCompositor')
        co.set_argument('--no-first-run')
        co.set_argument('--no-default-browser-check')
        co.set_argument('--disable-blink-features=AutomationControlled')
        co.set_argument('--exclude-switches=enable-automation')
        
        # 随机调试端口
        import socket
        def find_free_port():
            with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
                s.bind(('127.0.0.1', 0))
                return s.getsockname()[1]
        
        debug_port = find_free_port()
        co.set_address(f'127.0.0.1:{debug_port}')
        
        # 加载扩展
        patch = self._find_turnstile_patch()
        if patch:
            co.add_extension(path=patch)
            print(f"已加载Turnstile补丁: {os.path.basename(patch)}")
        
        print(f"Chrome配置: 用户数据目录={user_data_dir}, 调试端口={debug_port}")
        
        try:
            page = ChromiumPage(co)
            print("Chrome启动成功")
            return page
        except Exception as e:
            print(f"Chrome启动失败: {e}")
            # 清理用户数据目录
            import shutil
            try:
                shutil.rmtree(user_data_dir)
            except:
                pass
            raise

    def _solve_cf_challenge(self):
        # ... (代码不变)
        print("检测到CF挑战，开始处理...")
        for i in range(5):
            try:
                iframe = self.page.get_frame(src_contains="challenges.cloudflare.com")
                if iframe and iframe.ele('tag:input@type=checkbox'):
                    iframe.ele('tag:input@type=checkbox').click()
                    time.sleep(6)
                    if "Just a moment" not in self.page.title:
                        print("CF挑战处理成功。")
                        return
            except Exception as e:
                print(f"第{i + 1}次挑战处理失败: {e}")
            time.sleep(3)
        print("CF挑战处理失败。")

    def fetch_user(self, username: str) -> Optional[Union[Dict, List]]:
        """
        抓取指定用户的数据。
        成功则返回解析后的JSON数据 (dict或list)，失败则返回None。
        """
        url = f"{self.BASE_URL}{username}"
        try:
            print(f"访问: {url}")
            self.page.get(url, timeout=30)
            time.sleep(3)

            title = self.page.title
            print(f"页面标题: {title}")

            if any(k in title for k in ("Just a moment", "Checking your browser")) or "cf-turnstile" in self.page.html:
                self._solve_cf_challenge()

            # --- 核心逻辑：定位<pre>标签并解析 ---
            pre_tag = self.page.ele('tag:pre')
            if not pre_tag:
                print("错误: 页面中未找到<pre>标签。")
                return None

            json_string = pre_tag.text
            try:
                parsed_json = json.loads(json_string)
                print("成功将<pre>标签内容解析为JSON。")
                return parsed_json
            except json.JSONDecodeError:
                print("错误: <pre>标签内容无法解析为JSON。")
                return None

        except Exception as e:
            print(f"抓取过程中发生严重错误: {e}")
            return None

    @staticmethod
    def shutdown():
        if _GlobalBrowser.page:
            _GlobalBrowser.page.quit()
            _GlobalBrowser.page = None
            print("浏览器已关闭。")


atexit.register(CFScraper.shutdown)

# --- 使用示例 ---
if __name__ == '__main__':
    scraper = CFScraper()
    username_to_fetch = 'bbwwoai'

    print(f"\n--- 开始为用户 '{username_to_fetch}' 获取数据 ---")
    user_data = scraper.fetch_user(username_to_fetch)

    if user_data:
        print("\n✅ 数据获取成功！")

        # 直接使用返回的字典/列表
        if isinstance(user_data, dict) and 'data' in user_data:
            user_list = user_data.get('data', [])
            if user_list:
                first_user = user_list[0]
                print(f"  用户名: {first_user.get('username')}")
                print(f"  昵称: {first_user.get('name')}")
                print(f"  粉丝数: {first_user.get('followers')}")
            else:
                print("JSON中无用户数据条目。")
        else:
            # 如果返回的数据不是预期的格式，打印出来看看
            print("获取到的数据格式非预期，完整数据如下:")
            print(json.dumps(user_data, indent=2, ensure_ascii=False))

    else:
        print(f"\n❌ 未能为用户 '{username_to_fetch}' 获取到数据。")

