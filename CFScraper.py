#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Cloudflare 抓取工具，支持插件加载与增量缓存。"""
import os
import time
import json
import shutil
import zipfile
import atexit
import warnings
import tempfile
from typing import Optional, Dict, List, Union, Iterable

from DrissionPage import ChromiumPage, ChromiumOptions

# 抑制urllib3警告
warnings.filterwarnings('ignore', category=UserWarning, module='urllib3')


class _GlobalBrowser:
    page = None
    temp_dirs: List[str] = []


class CFScraper:
    BASE_URL = 'https://www.sotwe.com/api/v3/user/'

    @staticmethod
    def download_file(url: str, dest_path: str, timeout: int = 60) -> bool:
        """简易下载器：为 Twitter 媒体设置合理的头并直连下载。
        返回 True 表示成功写入文件。
        """
        try:
            import requests
            headers = {
                'User-Agent': 'Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36',
                'Referer': 'https://x.com/',
                'Accept': '*/*',
                'Connection': 'keep-alive',
            }
            with requests.get(url, headers=headers, stream=True, timeout=timeout) as r:
                r.raise_for_status()
                with open(dest_path, 'wb') as f:
                    for chunk in r.iter_content(chunk_size=1024 * 1024):
                        if chunk:
                            f.write(chunk)
            return True
        except Exception as e:
            print(f"下载失败: {url[:80]}... -> {e}")
            return False

    def __init__(self, config: Optional[object] = None):
        """初始化抓取器。

        Args:
            config: BotConfig 实例，可提供代理、插件等配置。
        """
        self.config = config
        if _GlobalBrowser.page is None:
            # 在启动新浏览器之前，先关闭所有旧的Chrome实例
            self._close_existing_chrome_instances()
            print("初始化浏览器...")
            extensions = self._collect_extension_paths()
            _GlobalBrowser.page = self._setup_browser(extensions=extensions)
            print("浏览器启动完成。")
        self.page = _GlobalBrowser.page

    def _close_existing_chrome_instances(self):
        """关闭所有由DrissionPage启动的Chrome调试实例"""
        import subprocess
        import psutil
        
        try:
            closed_count = 0
            # 遍历所有进程，查找Chrome调试实例
            for proc in psutil.process_iter(['pid', 'name', 'cmdline']):
                try:
                    # 检查进程名是否包含Chrome
                    if proc.info['name'] and 'Chrome' in proc.info['name']:
                        cmdline = proc.info.get('cmdline', [])
                        if cmdline:
                            # 检查是否有远程调试端口参数（说明是由DrissionPage启动的）
                            cmdline_str = ' '.join(cmdline)
                            if '--remote-debugging-port=' in cmdline_str:
                                print(f"发现旧的Chrome调试实例 (PID: {proc.info['pid']})，正在关闭...")
                                proc.terminate()  # 先尝试优雅关闭
                                try:
                                    proc.wait(timeout=3)  # 等待最多3秒
                                except psutil.TimeoutExpired:
                                    proc.kill()  # 如果超时则强制关闭
                                closed_count += 1
                except (psutil.NoSuchProcess, psutil.AccessDenied, psutil.ZombieProcess):
                    pass
            
            if closed_count > 0:
                print(f"✅ 已关闭 {closed_count} 个旧的Chrome调试实例")
                import time
                time.sleep(1)  # 等待进程完全关闭
            else:
                print("未发现需要关闭的旧Chrome实例")
                
        except ImportError:
            print("⚠️ 未安装psutil库，无法自动关闭旧Chrome实例")
            print("   可以运行: pip install psutil")
        except Exception as e:
            print(f"⚠️ 关闭旧Chrome实例时出错: {e}")
    
    def _find_turnstile_patch(self):
        # 搜索多个可能的插件路径
        for d in ["turnstilePatch", "./turnstilePatch", "CDP-bug-MouseEvent-.screenX-.screenY-patcher",
                  "turnstile-patch", "plugins/turnstilePatch", "extensions/turnstilePatch"]:
            if os.path.isdir(d) and os.path.isfile(os.path.join(d, "manifest.json")):
                return os.path.abspath(d)
        return None

    def _setup_browser(self, extensions: Optional[Iterable[str]] = None):
        """设置Chrome浏览器配置并加载扩展。"""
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

        # 如果配置了代理，优先设置
        self._apply_proxy_arguments(co)
        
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
        added_extensions = set()
        patch = self._find_turnstile_patch()
        if patch:
            co.add_extension(path=patch)
            added_extensions.add(os.path.abspath(patch))
            print(f"已加载Turnstile补丁: {os.path.basename(patch)}")

        if extensions:
            for ext_path in extensions:
                prepared = self._prepare_extension_path(ext_path)
                if not prepared:
                    continue
                abs_path = os.path.abspath(prepared)
                if abs_path in added_extensions:
                    continue
                try:
                    co.add_extension(path=abs_path)
                    added_extensions.add(abs_path)
                    print(f"已加载扩展: {abs_path}")
                except Exception as exc:
                    print(f"加载扩展 {abs_path} 失败: {exc}")
        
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
        print("检测到CF挑战，尝试自动处理...")
        keywords = ("Just a moment", "Checking your browser", "请稍候", "正在检查")
        max_wait_seconds = 60
        self._reset_turnstile()
        start = time.time()

        while time.time() - start < max_wait_seconds:
            if self._get_turnstile_response():
                print("已获取Turnstile令牌，挑战通过。")
                return

            if self._click_turnstile_checkbox():
                time.sleep(2)
                continue

            title = self.page.title or ""
            pre_tag = self.page.ele('tag:pre', timeout=0.5)
            if pre_tag or not any(keyword in title for keyword in keywords):
                print("CF挑战处理成功。")
                return

            time.sleep(1.5)

        print("CF挑战处理失败或超时，可能需要手动介入。")

    def _reset_turnstile(self):
        try:
            self.page.run_js("try { turnstile.reset() } catch(e) { }")
        except Exception:
            pass

    def _get_turnstile_response(self) -> Optional[str]:
        try:
            response = self.page.run_js(
                "try { return turnstile.getResponse && turnstile.getResponse(); } catch(e) { return null; }"
            )
            if response:
                return str(response)
        except Exception:
            pass
        return None

    def _click_turnstile_checkbox(self) -> bool:
        try:
            challenge_solution = self.page.ele('@name=cf-turnstile-response', timeout=0.5)
            if not challenge_solution:
                return False

            wrapper = challenge_solution.parent()
            if not wrapper:
                return False

            shadow = getattr(wrapper, 'shadow_root', None)
            if not shadow:
                return False

            iframe = shadow.ele('tag:iframe')
            if not iframe:
                return False

            iframe_body = iframe.ele('tag:body')
            if not iframe_body:
                return False

            iframe_shadow = getattr(iframe_body, 'shadow_root', None)
            if not iframe_shadow:
                return False

            button = iframe_shadow.ele('tag:input')
            if not button:
                return False

            button.click()
            return True
        except Exception:
            return False

    def fetch_user(self, username: str) -> Optional[Union[Dict, List]]:
        """
        抓取指定用户的数据。
        成功则返回解析后的JSON数据 (dict或list)，失败则返回None。
        """
        url = f"{self.BASE_URL}{username}"
        try:
            # print(f"访问: {url}")  # 已关闭详细日志
            self.page.get(url, timeout=30)
            time.sleep(3)

            title = self.page.title
            # print(f"页面标题: {title}")  # 已关闭详细日志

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
                # print("成功将<pre>标签内容解析为JSON。")  # 已关闭详细日志
                return parsed_json
            except json.JSONDecodeError:
                print("错误: <pre>标签内容无法解析为JSON。")
                return None

        except Exception as e:
            print(f"抓取过程中发生严重错误: {e}")
            return None

    def _collect_extension_paths(self) -> List[str]:
        """从配置中收集额外需要加载的扩展路径。"""
        paths: List[str] = []
        if self.config:
            raw_list = getattr(self.config, 'config', {}).get('chromium_extensions') or []
            for item in raw_list:
                abs_path = os.path.abspath(item)
                if os.path.exists(abs_path):
                    paths.append(abs_path)
                else:
                    print(f"提示: 扩展路径不存在，已跳过 -> {item}")
        return paths

    def _prepare_extension_path(self, path: str) -> Optional[str]:
        """支持zip/目录/crx的扩展路径准备。"""
        if not path:
            return None
        if path.lower().endswith('.zip'):
            return self._extract_extension_zip(path)
        return path if os.path.exists(path) else None

    def _extract_extension_zip(self, zip_path: str) -> Optional[str]:
        """将zip扩展解压到临时目录并返回目录路径。"""
        if not os.path.exists(zip_path):
            print(f"提示: 扩展压缩包不存在，已跳过 -> {zip_path}")
            return None
        temp_dir = None
        try:
            temp_dir = tempfile.mkdtemp(prefix='chrome_ext_')
            with zipfile.ZipFile(zip_path, 'r') as zf:
                zf.extractall(temp_dir)
            _GlobalBrowser.temp_dirs.append(temp_dir)
            return temp_dir
        except Exception as exc:
            print(f"解压扩展失败 {zip_path}: {exc}")
            try:
                if temp_dir:
                    shutil.rmtree(temp_dir)
            except Exception:
                pass
            return None

    def _apply_proxy_arguments(self, options: ChromiumOptions):
        """根据配置应用代理设置。"""
        if not self.config:
            return

        proxy_conf = getattr(self.config, 'config', {}).get('proxy') or {}
        proxy_url = proxy_conf.get('url') if isinstance(proxy_conf, dict) else None
        if proxy_url:
            options.set_argument(f'--proxy-server={proxy_url}')

    @staticmethod
    def shutdown():
        """关闭浏览器并清理所有Chrome调试实例"""
        # 先关闭当前浏览器实例
        if _GlobalBrowser.page:
            try:
                _GlobalBrowser.page.quit()
            except Exception:
                pass
            _GlobalBrowser.page = None
        
        # 清理所有Chrome调试实例（与启动时的逻辑一致）
        try:
            import psutil
            closed_count = 0
            for proc in psutil.process_iter(['pid', 'name', 'cmdline']):
                try:
                    if proc.info['name'] and 'Chrome' in proc.info['name']:
                        cmdline = proc.info.get('cmdline', [])
                        if cmdline:
                            cmdline_str = ' '.join(cmdline)
                            if '--remote-debugging-port=' in cmdline_str:
                                print(f"关闭Chrome调试实例 (PID: {proc.info['pid']})")
                                proc.terminate()
                                try:
                                    proc.wait(timeout=3)
                                except psutil.TimeoutExpired:
                                    proc.kill()
                                closed_count += 1
                except (psutil.NoSuchProcess, psutil.AccessDenied, psutil.ZombieProcess):
                    pass
            
            if closed_count > 0:
                print(f"✅ 已关闭 {closed_count} 个Chrome调试实例")
            else:
                print("浏览器已关闭。")
        except ImportError:
            print("浏览器已关闭。")
        except Exception as e:
            print(f"关闭Chrome实例时出错: {e}")
        
        # 清理临时目录
        for temp_dir in list(_GlobalBrowser.temp_dirs):
            try:
                shutil.rmtree(temp_dir, ignore_errors=True)
            finally:
                _GlobalBrowser.temp_dirs.remove(temp_dir)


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
