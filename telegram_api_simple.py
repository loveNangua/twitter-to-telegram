"""
简单的 Telegram Bot API 封装，支持 CF Worker 代理
"""
import httpx
import asyncio
import json
from typing import Optional, Dict, List, Union

class SimpleTelegramBot:
    """简单的 Telegram Bot API 封装"""
    
    def __init__(self, token: str, use_cf_worker: bool = True):
        self.token = token
        if use_cf_worker:
            self.base_url = f"https://tgbot.adorerx0107.workers.dev/bot{token}"
        else:
            self.base_url = f"https://api.telegram.org/bot{token}"
        self.client = httpx.AsyncClient(timeout=30.0)
    
    async def __aenter__(self):
        return self
    
    async def __aexit__(self, exc_type, exc_val, exc_tb):
        await self.client.aclose()
    
    async def _request(self, method: str, **kwargs) -> Dict:
        """发送 API 请求"""
        url = f"{self.base_url}/{method}"
        response = await self.client.post(url, json=kwargs)
        data = response.json()
        if not data.get("ok"):
            raise Exception(f"Telegram API error: {data.get('description', 'Unknown error')}")
        return data.get("result")
    
    async def get_me(self) -> Dict:
        """获取 Bot 信息"""
        return await self._request("getMe")
    
    async def send_message(self, chat_id: Union[int, str], text: str, 
                          parse_mode: Optional[str] = None,
                          disable_web_page_preview: bool = False) -> Dict:
        """发送消息"""
        params = {
            "chat_id": chat_id,
            "text": text,
            "disable_web_page_preview": disable_web_page_preview
        }
        if parse_mode:
            params["parse_mode"] = parse_mode
        return await self._request("sendMessage", **params)
    
    async def send_photo(self, chat_id: Union[int, str], photo: Union[str, bytes],
                        caption: Optional[str] = None,
                        parse_mode: Optional[str] = None) -> Dict:
        """发送图片"""
        params = {"chat_id": chat_id}
        if caption:
            params["caption"] = caption
        if parse_mode:
            params["parse_mode"] = parse_mode
        
        if isinstance(photo, str):
            # URL
            params["photo"] = photo
            return await self._request("sendPhoto", **params)
        else:
            # 文件
            files = {"photo": photo}
            url = f"{self.base_url}/sendPhoto"
            response = await self.client.post(url, data=params, files=files)
            data = response.json()
            if not data.get("ok"):
                raise Exception(f"Telegram API error: {data.get('description', 'Unknown error')}")
            return data.get("result")
    
    async def send_video(self, chat_id: Union[int, str], video: Union[str, bytes],
                        caption: Optional[str] = None,
                        parse_mode: Optional[str] = None) -> Dict:
        """发送视频"""
        params = {"chat_id": chat_id}
        if caption:
            params["caption"] = caption
        if parse_mode:
            params["parse_mode"] = parse_mode
        
        if isinstance(video, str):
            # URL
            params["video"] = video
            return await self._request("sendVideo", **params)
        else:
            # 文件
            files = {"video": video}
            url = f"{self.base_url}/sendVideo"
            response = await self.client.post(url, data=params, files=files)
            data = response.json()
            if not data.get("ok"):
                raise Exception(f"Telegram API error: {data.get('description', 'Unknown error')}")
            return data.get("result")
    
    async def send_media_group(self, chat_id: Union[int, str], media: List[Dict]) -> List[Dict]:
        """发送媒体组"""
        params = {
            "chat_id": chat_id,
            "media": json.dumps(media)
        }
        return await self._request("sendMediaGroup", **params)
    
    async def get_updates(self, offset: Optional[int] = None, 
                         limit: int = 100,
                         timeout: int = 30) -> List[Dict]:
        """获取更新（用于轮询）"""
        params = {"limit": limit, "timeout": timeout}
        if offset is not None:
            params["offset"] = offset
        return await self._request("getUpdates", **params)
    
    async def set_my_commands(self, commands: List[Dict]) -> bool:
        """设置 Bot 命令菜单"""
        return await self._request("setMyCommands", commands=commands)
    
    async def delete_message(self, chat_id: Union[int, str], message_id: int) -> bool:
        """删除消息"""
        return await self._request("deleteMessage", chat_id=chat_id, message_id=message_id)
    
    async def answer_callback_query(self, callback_query_id: str, 
                                   text: Optional[str] = None,
                                   show_alert: bool = False) -> bool:
        """响应回调查询"""
        params = {"callback_query_id": callback_query_id, "show_alert": show_alert}
        if text:
            params["text"] = text
        return await self._request("answerCallbackQuery", **params)


# 测试代码
async def test():
    """测试 CF Worker 代理"""
    bot = SimpleTelegramBot(
        token="6421092924:AAGAMku_2vJwdQQ1giq4EMZ_RFG7ELsgWuY",
        use_cf_worker=True  # 使用 CF Worker
    )
    
    async with bot:
        try:
            # 测试获取 Bot 信息
            bot_info = await bot.get_me()
            print(f"✅ 连接成功！")
            print(f"Bot 用户名: @{bot_info['username']}")
            print(f"Bot 名称: {bot_info['first_name']}")
            
            # 测试发送消息（需要有效的 chat_id）
            # await bot.send_message(chat_id=123456, text="Hello from CF Worker!")
            
        except Exception as e:
            print(f"❌ 错误: {e}")


if __name__ == "__main__":
    asyncio.run(test())