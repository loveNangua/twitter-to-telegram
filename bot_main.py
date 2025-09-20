#!/usr/bin/env python3
"""
Twitter to Telegram Bot - 主运行文件

使用方法:
    python bot_main.py                    # 运行Bot
    python bot_main.py --check-config     # 检查配置
    python bot_main.py --setup           # 初始化设置
"""

import asyncio
import argparse
import signal
import sys
import logging
from pathlib import Path

from bot_config import BotConfig
from subscription_manager import SubscriptionManager
# 根据配置选择使用的Bot实现
try:
    # 优先尝试使用CF Worker版本
    from telegram_bot_cf_full import TwitterSubscriptionBotCF as TwitterSubscriptionBot
    USE_CF_WORKER = True
except ImportError:
    # 如果没有CF版本，使用原版
    from telegram_bot import TwitterSubscriptionBot
    USE_CF_WORKER = False
from twitter_fetcher import TwitterFetcher, TweetScheduler
from telegram_sender import TelegramSender

logger = logging.getLogger(__name__)


class BotManager:
    """Bot管理器，统一管理所有组件"""
    
    def __init__(self, config_file: str = "bot_config.json"):
        self.config = BotConfig(config_file)
        self.bot = None
        self.scheduler = None
        self.twitter_fetcher = None
        self.running = False
        self.bot_task = None
        self.scheduler_task = None
        
        # 设置日志
        self.config.setup_logging()
        logger.info("Bot管理器已初始化")
    
    async def initialize(self):
        """初始化所有组件"""
        try:
            # 动态更新 user_batch_size 为订阅用户总数
            self.config.update_user_batch_size_from_db()
            
            # 验证配置
            config_errors = self.config.validate()
            if config_errors:
                error_msg = "配置验证失败:\n" + "\n".join(f"- {k}: {v}" for k, v in config_errors.items())
                raise ValueError(error_msg)
            
            # 创建组件
            logger.info("正在初始化组件...")
            
            # 创建Bot
            if USE_CF_WORKER:
                logger.info("使用 CF Worker 代理版本")
            else:
                logger.info("使用标准版本")
            self.bot = TwitterSubscriptionBot(self.config)
            await self.bot.initialize()
            if hasattr(self.bot, 'setup_handlers'):
                self.bot.setup_handlers()
            
            # 创建Twitter获取器
            self.twitter_fetcher = TwitterFetcher(self.config)
            
            # 将Twitter fetcher传递给Bot，以便立即获取功能
            self.bot.set_twitter_fetcher(self.twitter_fetcher)
            
            # 创建调度器
            self.scheduler = TweetScheduler(
                self.bot.subscription_manager,
                self.twitter_fetcher,
                self.bot,
                self.config
            )
            # 将scheduler注入bot，供 /setinterval 使用
            self.bot._scheduler = self.scheduler
            
            logger.info("所有组件初始化完成")
            
        except Exception as e:
            logger.error(f"初始化失败: {e}")
            raise
    
    async def start(self):
        """启动Bot"""
        if self.running:
            logger.warning("Bot已经在运行")
            return
        
        try:
            await self.initialize()
            
            logger.info("正在启动Bot服务...")
            self.running = True
            
            # 创建任务
            self.bot_task = asyncio.create_task(self.bot.run_polling())
            self.scheduler_task = asyncio.create_task(self.scheduler.start())
            
            # 设置信号处理
            self._setup_signal_handlers()
            
            logger.info("🤖 Bot已启动并开始运行")
            logger.info(f"📊 配置文件: {self.config.config_file}")
            logger.info(f"🔄 检查间隔: {self.config.check_interval}秒")
            
            # 监控任务运行状态，支持自动重启
            while self.running:
                try:
                    # 等待任务完成（或被中断）
                    done, pending = await asyncio.wait(
                        [self.bot_task, self.scheduler_task],
                        return_when=asyncio.FIRST_COMPLETED,
                        timeout=60  # 每60秒检查一次状态
                    )
                    
                    # 检查完成的任务
                    for task in done:
                        if task.exception():
                            exc = task.exception()
                            logger.error(f"任务异常: {exc}")
                            
                            # 如果是Bot任务异常，尝试重启
                            if task == self.bot_task:
                                logger.info("Bot任务异常，准备重启...")
                                # 取消调度器任务
                                if self.scheduler_task and not self.scheduler_task.done():
                                    self.scheduler_task.cancel()
                                    try:
                                        await self.scheduler_task
                                    except asyncio.CancelledError:
                                        pass
                                
                                # 重新创建任务
                                await asyncio.sleep(5)  # 等待5秒
                                if self.running:
                                    logger.info("重启Bot和调度器...")
                                    self.bot_task = asyncio.create_task(self.bot.run_polling())
                                    self.scheduler_task = asyncio.create_task(self.scheduler.start())
                            
                            # 如果是调度器任务异常，重启调度器
                            elif task == self.scheduler_task:
                                logger.info("调度器任务异常，准备重启...")
                                await asyncio.sleep(5)
                                if self.running:
                                    logger.info("重启调度器...")
                                    self.scheduler_task = asyncio.create_task(self.scheduler.start())
                    
                    # 如果没有任务完成（超时），继续监控
                    if not done:
                        continue
                        
                except asyncio.CancelledError:
                    logger.info("监控任务被取消")
                    break
                except Exception as e:
                    logger.error(f"监控过程中发生错误: {e}")
                    await asyncio.sleep(10)  # 等待10秒后继续监控
            
        except KeyboardInterrupt:
            logger.info("收到中断信号")
        except Exception as e:
            logger.error(f"运行时错误: {e}")
            raise
        finally:
            await self.stop()
    
    async def stop(self):
        """停止Bot"""
        if not self.running:
            return
        
        logger.info("正在停止Bot...")
        self.running = False
        
        try:
            # 取消任务
            if self.bot_task and not self.bot_task.done():
                self.bot_task.cancel()
                try:
                    await self.bot_task
                except asyncio.CancelledError:
                    pass
            
            if self.scheduler_task and not self.scheduler_task.done():
                self.scheduler_task.cancel()
                try:
                    await self.scheduler_task
                except asyncio.CancelledError:
                    pass
            
            # 停止组件
            if self.scheduler:
                await self.scheduler.stop()
            
            if self.bot:
                await self.bot.stop()
            
            logger.info("Bot已安全停止")
            
        except Exception as e:
            logger.error(f"停止Bot时发生错误: {e}")
    
    def _setup_signal_handlers(self):
        """设置信号处理器"""
        def signal_handler(signum, frame):
            logger.info(f"收到信号 {signum}")
            # 在事件循环中调用停止方法
            asyncio.create_task(self.stop())
        
        # 设置信号处理
        signal.signal(signal.SIGINT, signal_handler)
        signal.signal(signal.SIGTERM, signal_handler)
    
    def get_status(self) -> dict:
        """获取Bot状态"""
        status = {
            'running': self.running,
            'config_file': str(self.config.config_file),
            'bot_initialized': self.bot is not None,
            'scheduler_initialized': self.scheduler is not None,
        }

        if self.scheduler:
            status.update(self.scheduler.get_status())

        if self.bot and self.bot.subscription_manager:
            status['subscription_stats'] = self.bot.subscription_manager.get_subscription_stats()

        return status


def check_config(config_file: str = "bot_config.json"):
    """检查配置文件"""
    print("🔧 检查配置文件...")
    
    try:
        config = BotConfig(config_file)
        errors = config.validate()
        
        if errors:
            print("❌ 配置验证失败:")
            for key, error in errors.items():
                print(f"  - {key}: {error}")
            return False
        else:
            print("✅ 配置文件验证通过")
            print(f"📁 配置文件: {config.config_file}")
            print(f"🤖 Bot Token: {'已配置' if config.bot_token != 'YOUR_BOT_TOKEN_HERE' else '未配置'}")
            print(f"⏱️ 检查间隔: {config.check_interval}秒")
            print(f"👥 管理员数量: {len(config.admin_ids)}")
            return True
            
    except Exception as e:
        print(f"❌ 检查配置时发生错误: {e}")
        return False


def setup_bot(config_file: str = "bot_config.json"):
    """初始化设置Bot"""
    print("🚀 Bot初始化设置")
    
    config_path = Path(config_file)
    
    if config_path.exists():
        print(f"📁 配置文件已存在: {config_file}")
        overwrite = input("是否覆盖现有配置？(y/N): ").lower().strip() == 'y'
        if not overwrite:
            print("设置已取消")
            return
    
    # 创建配置
    config = BotConfig(config_file)
    
    print("\n请提供以下配置信息:")
    
    # Bot Token
    while True:
        bot_token = input("Telegram Bot Token: ").strip()
        if bot_token:
            config.set('bot_token', bot_token)
            break
        print("❌ Bot Token不能为空")
    
    # 检查间隔
    while True:
        try:
            interval = int(input(f"检查间隔（秒，默认{config.DEFAULT_CONFIG['check_interval']}）: ") or config.DEFAULT_CONFIG['check_interval'])
            if 30 <= interval <= 86400:
                config.set('check_interval', interval)
                break
            else:
                print("❌ 检查间隔必须在30-86400秒之间（30秒到24小时）")
        except ValueError:
            print("❌ 请输入有效的数字")
    
    # 管理员ID
    admin_input = input("管理员Telegram ID（多个用逗号分隔，可选）: ").strip()
    if admin_input:
        try:
            admin_ids = [int(id.strip()) for id in admin_input.split(',') if id.strip()]
            config.set('admin_ids', admin_ids)
        except ValueError:
            print("⚠️ 管理员ID格式错误，已跳过")
    
    # 保存配置
    config.save_config()
    
    print(f"\n✅ 配置已保存到: {config_file}")
    print("现在可以运行: python bot_main.py")


async def test_bot_connection(config_file: str = "bot_config.json"):
    """测试Bot连接"""
    print("🔗 测试Bot连接...")
    
    try:
        config = BotConfig(config_file)
        
        if config.bot_token == 'YOUR_BOT_TOKEN_HERE':
            print("❌ 请先配置Bot Token")
            return False
        
        sender = TelegramSender(config)
        
        if await sender.test_connection():
            print("✅ Bot连接测试成功")
            return True
        else:
            print("❌ Bot连接测试失败")
            return False
            
    except Exception as e:
        print(f"❌ 连接测试出错: {e}")
        return False


def main():
    """主函数"""
    parser = argparse.ArgumentParser(description='Twitter to Telegram Bot')
    parser.add_argument('--config', '-c', default='bot_config.json', 
                       help='配置文件路径（默认: bot_config.json）')
    parser.add_argument('--check-config', action='store_true', 
                       help='检查配置文件')
    parser.add_argument('--setup', action='store_true', 
                       help='初始化设置')
    parser.add_argument('--test-connection', action='store_true', 
                       help='测试Bot连接')
    parser.add_argument('--verbose', '-v', action='store_true', 
                       help='详细输出')
    
    args = parser.parse_args()
    
    # 设置日志级别
    if args.verbose:
        logging.basicConfig(level=logging.DEBUG)
    
    # 处理不同的操作
    if args.check_config:
        success = check_config(args.config)
        sys.exit(0 if success else 1)
    
    elif args.setup:
        setup_bot(args.config)
        sys.exit(0)
    
    elif args.test_connection:
        success = asyncio.run(test_bot_connection(args.config))
        sys.exit(0 if success else 1)
    
    else:
        # 运行Bot
        try:
            manager = BotManager(args.config)
            asyncio.run(manager.start())
        except KeyboardInterrupt:
            print("\n👋 Bot已停止")
        except Exception as e:
            logger.error(f"启动失败: {e}")
            sys.exit(1)


if __name__ == "__main__":
    main()
