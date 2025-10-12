#!/usr/bin/env python3
"""向订阅表的首个 chat 发送测试消息"""

import argparse
import asyncio
import logging
import sqlite3
from pathlib import Path

from bot_config import BotConfig
from telegram_sender import TelegramSender


async def main_async(args):
    logging.basicConfig(level=logging.INFO,
                        format='%(asctime)s - %(name)s - %(levelname)s - %(message)s')

    config = BotConfig(args.config)

    subs_path = Path(config.subscriptions_file)
    if not subs_path.exists():
        logging.error("订阅数据库不存在: %s", subs_path)
        return 1

    conn = sqlite3.connect(subs_path)
    cur = conn.cursor()
    cur.execute('SELECT chat_id FROM subscriptions ORDER BY ROWID LIMIT 1')
    row = cur.fetchone()
    conn.close()

    if not row:
        logging.error('订阅表为空，无法确定 chat_id。')
        return 1

    chat_id = str(row[0])
    logging.info('使用订阅表中的 chat_id: %s', chat_id)

    sender = TelegramSender(config)

    try:
        if not await sender.test_connection():
            logging.error('Bot 连接失败，请检查配置。')
            return 1

        await sender.send_notification(chat_id=chat_id, message=args.message)
        await sender.flush_pending_uploads()
        logging.info('✅ 测试消息已发送。')
        return 0
    finally:
        await sender.shutdown()


def main():
    parser = argparse.ArgumentParser(description='向订阅表的首个 chat 发送测试消息')
    parser.add_argument('--config', '-c', default='bot_config.json',
                        help='配置文件路径（默认 bot_config.json）')
    parser.add_argument('--message', '-m', default='🧪 这是一个测试消息',
                        help='要发送的文本内容')
    args = parser.parse_args()
    raise SystemExit(asyncio.run(main_async(args)))


if __name__ == '__main__':
    main()
