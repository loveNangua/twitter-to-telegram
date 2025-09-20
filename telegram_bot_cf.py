#!/usr/bin/env python3
"""
简化版 Telegram Bot - 使用 httpx 直接调用 CF Worker
"""
import asyncio
import httpx
import json
import logging
from typing import Dict, List, Optional, Any
from dataclasses import dataclass

logger = logging.getLogger(__name__)
logging.basicConfig(level=logging.INFO)

@dataclass
class BotConfig:
    bot_token: str
    cf_worker_url: str = "https://tgbot.adorerx0107.workers.dev"
    admin_ids: List[int] = None
    
    def __post_init__(self):
        if self.admin_ids is None:
            self.admin_ids = []

class TelegramBotCF:
    """使用 CF Worker 的 Telegram Bot"""
    
    def __init__(self, token: str, worker_url: str = "https://tgbot.adorerx0107.workers.dev"):
        self.token = token
        self.base_url = f"{worker_url}/bot{token}"
        self.client = httpx.AsyncClient(timeout=30.0)
        self.bot_info = None
        
    async def api_call(self, method: str, **kwargs) -> Dict:
        """调用 Telegram API"""
        url = f"{self.base_url}/{method}"
        
        try:
            if kwargs:
                response = await self.client.post(url, json=kwargs)
            else:
                response = await self.client.get(url)
                
            data = response.json()
            
            if not data.get('ok'):
                raise Exception(f"API Error: {data.get('description', 'Unknown error')}")
                
            return data.get('result')
            
        except Exception as e:
            logger.error(f"API call failed: {e}")
            raise
    
    async def get_me(self) -> Dict:
        """获取 Bot 信息"""
        return await self.api_call('getMe')
    
    async def send_message(self, chat_id: int, text: str, **kwargs) -> Dict:
        """发送消息"""
        return await self.api_call(
            'sendMessage',
            chat_id=chat_id,
            text=text,
            **kwargs
        )
    
    async def get_updates(self, offset: Optional[int] = None, timeout: int = 30) -> List[Dict]:
        """获取更新"""
        params = {'timeout': timeout}
        if offset:
            params['offset'] = offset
        return await self.api_call('getUpdates', **params)
    
    async def set_webhook(self, url: str = "") -> bool:
        """设置或删除 Webhook"""
        result = await self.api_call('setWebhook', url=url)
        return result
    
    async def delete_webhook(self) -> bool:
        """删除 Webhook"""
        return await self.set_webhook("")
    
    async def set_my_commands(self, commands: List[Dict]) -> bool:
        """设置 Bot 命令"""
        return await self.api_call('setMyCommands', commands=commands)
    
    async def initialize(self):
        """初始化 Bot"""
        # 获取 Bot 信息
        self.bot_info = await self.get_me()
        logger.info(f"Bot connected: @{self.bot_info['username']}")
        
        # 删除可能存在的 webhook
        await self.delete_webhook()
        logger.info("Webhook cleared")
        
        # 设置命令菜单
        commands = [
            {"command": "start", "description": "开始使用机器人"},
            {"command": "help", "description": "显示帮助信息"},
            {"command": "sub", "description": "订阅Twitter用户"},
            {"command": "unsub", "description": "取消订阅"},
            {"command": "list", "description": "查看订阅列表"},
        ]
        await self.set_my_commands(commands)
        logger.info("Commands set")
        
        return True
    
    async def handle_message(self, message: Dict):
        """处理消息"""
        chat_id = message['chat']['id']
        text = message.get('text', '')
        
        if text == '/start':
            await self.send_message(
                chat_id,
                f"🤖 欢迎使用 Twitter 订阅机器人！\n"
                f"Bot: @{self.bot_info['username']}\n"
                f"使用 CF Worker 代理连接成功！\n\n"
                f"可用命令:\n"
                f"/help - 显示帮助\n"
                f"/sub - 订阅用户\n"
                f"/unsub - 取消订阅\n"
                f"/list - 查看订阅"
            )
        elif text == '/help':
            await self.send_message(
                chat_id,
                "📖 使用说明\n\n"
                "/sub username - 订阅Twitter用户\n"
                "/unsub username - 取消订阅\n"
                "/list - 查看当前订阅列表\n\n"
                "示例: /sub elonmusk"
            )
        elif text.startswith('/sub'):
            parts = text.split()
            if len(parts) < 2:
                await self.send_message(chat_id, "请提供用户名，例如: /sub elonmusk")
            else:
                username = parts[1].replace('@', '')
                await self.send_message(chat_id, f"✅ 已订阅 @{username}")
        elif text == '/list':
            await self.send_message(chat_id, "📋 当前订阅列表:\n（功能开发中）")
        else:
            if text and text.startswith('/'):
                await self.send_message(chat_id, "❓ 未知命令，请使用 /help 查看帮助")
    
    async def run_polling(self):
        """运行轮询模式"""
        logger.info("Starting polling...")
        offset = None
        
        while True:
            try:
                updates = await self.get_updates(offset=offset, timeout=30)
                
                for update in updates:
                    offset = update['update_id'] + 1
                    
                    # 处理消息
                    if 'message' in update:
                        await self.handle_message(update['message'])
                        
            except KeyboardInterrupt:
                break
            except Exception as e:
                logger.error(f"Polling error: {e}")
                await asyncio.sleep(5)
    
    async def close(self):
        """关闭客户端"""
        await self.client.aclose()

async def test_bot():
    """测试 Bot 连接"""
    # 从配置文件读取 token
    try:
        with open('bot_config.json', 'r') as f:
            config = json.load(f)
            token = config['bot_token']
    except Exception as e:
        logger.error(f"Failed to load config: {e}")
        return
    
    bot = TelegramBotCF(token)
    
    try:
        # 初始化
        await bot.initialize()
        logger.info("✅ Bot初始化成功！")
        logger.info(f"Bot用户名: @{bot.bot_info['username']}")
        logger.info(f"Bot名称: {bot.bot_info['first_name']}")
        
        # 发送测试消息（如果有配置管理员）
        if config.get('admin_ids'):
            admin_id = config['admin_ids'][0]
            await bot.send_message(
                admin_id,
                "✅ Bot已启动！\n使用CF Worker代理成功连接。"
            )
            logger.info(f"已向管理员 {admin_id} 发送启动通知")
        
        # 运行轮询
        logger.info("开始接收消息...")
        await bot.run_polling()
        
    except Exception as e:
        logger.error(f"Bot error: {e}")
    finally:
        await bot.close()

if __name__ == "__main__":
    asyncio.run(test_bot())