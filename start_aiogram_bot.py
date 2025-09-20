#!/usr/bin/env python3
"""
启动使用 aiogram 和 CF Worker 的 Telegram Bot
"""
import asyncio
import logging
import sys
from pathlib import Path

# 添加项目路径
sys.path.append(str(Path(__file__).parent))

from telegram_bot_aiogram import TwitterSubscriptionBotAiogram
from bot_config import BotConfig

# 配置日志
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s',
    handlers=[
        logging.StreamHandler(),
        logging.FileHandler('bot_aiogram.log')
    ]
)

logger = logging.getLogger(__name__)

async def main():
    """主函数"""
    try:
        # 加载配置
        config = BotConfig('bot_config.json')
        logger.info("配置加载成功")
        
        # 创建Bot（使用CF Worker）
        bot = TwitterSubscriptionBotAiogram(config, use_cf_worker=True)
        logger.info("Bot创建成功，使用CF Worker代理")
        
        # 运行Bot
        await bot.run()
        
    except FileNotFoundError:
        logger.error(
            "找不到配置文件 bot_config.json\n"
            "请从 bot_config.example.json 复制并配置您的设置"
        )
        sys.exit(1)
    except Exception as e:
        logger.error(f"Bot运行失败: {e}", exc_info=True)
        sys.exit(1)

if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        logger.info("收到中断信号，正在关闭Bot...")
    except Exception as e:
        logger.error(f"程序异常退出: {e}")
        sys.exit(1)