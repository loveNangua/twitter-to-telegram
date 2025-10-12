#!/usr/bin/env python3
"""
测试脚本：获取所有订阅用户在指定时间戳之后的推文

特点：
- 读取当前订阅数据库，遍历所有订阅用户名
- 只筛选在基准时间（默认 2025-10-11 00:30:00）之后的推文
- 不修改生产数据库，也不会写入 tweet_cache 或新增缓存文件
- 支持仅打印结果，或限制输出数量，方便人工验证

用法示例：
    python test_all_subscriptions.py                      # 使用默认基准 2025-10-11 00:30
    python test_all_subscriptions.py --limit 3            # 每个用户只展示前 3 条
"""

import argparse
import asyncio
import logging
from datetime import datetime
from typing import Dict, List, Optional

from bot_config import BotConfig
from subscription_manager import SubscriptionManager
from twitter_fetcher import TwitterFetcher, UserTweetState
from telegram_sender import TelegramSender
from TwitterToTelegramConverter import TwitterToTelegramConverter
from CFScraper import CFScraper

logger = logging.getLogger(__name__)
BASELINE_DEFAULT = "2025-10-11T00:30:00"


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="获取所有订阅用户的增量推文")
    parser.add_argument(
        "--config",
        default="bot_config.json",
        help="配置文件路径 (默认: bot_config.json)"
    )
    parser.add_argument(
        "--limit",
        type=int,
        default=0,
        help="限制每个账户展示的推文条数 (0 表示不限制)"
    )
    parser.add_argument(
        "--verbose",
        action="store_true",
        help="输出更详细的日志"
    )
    parser.add_argument(
        "--send",
        action="store_true",
        help="将结果发送到 Telegram 机器人以测试速度"
    )
    parser.add_argument(
        "--chat",
        help="发送目标 chat_id（默认使用配置中的第一个 admin_id）"
    )
    parser.add_argument(
        "--sleep",
        type=float,
        default=1.0,
        help="连续发送之间的延时秒数 (默认 1.0)"
    )
    parser.add_argument(
        "--fetch-workers",
        type=int,
        default=None,
        help="临时设置抓取并发 worker 数量"
    )
    return parser.parse_args()


def parse_baseline_ts(baseline: str) -> int:
    dt = datetime.fromisoformat(baseline.replace("Z", "+00:00"))
    return int(dt.timestamp())


class EphemeralCache:
    """只读缓存，避免修改生产 tweet_cache"""

    def __init__(self, baseline_timestamp: int):
        self.baseline_timestamp = baseline_timestamp
        self.user_states: Dict[str, UserTweetState] = {}
        self.use_sqlite = False

    def get_user_state(self, username: str, sliding_window_size: int) -> UserTweetState:
        key = username.lower()
        state = self.user_states.get(key)
        if not state:
            state = UserTweetState(username, sliding_window_size)
            state.last_timestamp = self.baseline_timestamp
            state.sliding_window_size = sliding_window_size
            self.user_states[key] = state
        return state

    def save_cache(self):
        return None

    def cleanup_old_cache(self, *_args, **_kwargs):
        return None


def build_fetcher(config: BotConfig, cache: EphemeralCache) -> TwitterFetcher:
    fetcher: TwitterFetcher = object.__new__(TwitterFetcher)  # type: ignore
    fetcher.config = config
    fetcher.scraper = CFScraper(config=config)
    fetcher.cache = cache
    fetcher.running = False
    fetcher.fetch_stats = {
        'total_fetches': 0,
        'successful_fetches': 0,
        'failed_fetches': 0,
        'new_tweets_found': 0,
        'last_run': None
    }
    return fetcher


async def fetch_for_user(fetcher: TwitterFetcher, username: str, limit: int) -> List[Dict]:
    tweets = await fetcher.fetch_user_tweets(username, get_all_for_new_user=False)
    if limit and limit > 0:
        return tweets[:limit]
    return tweets


def extract_unix_ts(tweet: Dict) -> int:
    """提取推文的 Unix 秒级时间戳，无法解析则返回 0"""
    candidates = [
        tweet.get('timestamp'),
        tweet.get('createdAt'),
        tweet.get('created'),
        tweet.get('created_at'),
    ]

    for value in candidates:
        if value in (None, ''):
            continue
        try:
            if isinstance(value, (int, float)):
                # 判断是否为毫秒
                if value > 10 ** 12:  # 粗略判断毫秒
                    return int(value // 1000)
                return int(value)
            if isinstance(value, str):
                # 尝试整数
                try:
                    num = int(value)
                    if num > 10 ** 12:
                        return num // 1000
                    return num
                except ValueError:
                    dt = datetime.fromisoformat(value.replace('Z', '+00:00'))
                    return int(dt.timestamp())
        except Exception:
            continue
    return 0


async def main():
    args = parse_args()

    logging.basicConfig(
        level=logging.DEBUG if args.verbose else logging.INFO,
        format='%(asctime)s - %(name)s - %(levelname)s - %(message)s',
        datefmt='%Y-%m-%d %H:%M:%S'
    )

    script_start = datetime.now()

    config = BotConfig(args.config)
    subs_manager = SubscriptionManager(config.subscriptions_file)
    all_users = sorted(subs_manager.get_all_subscribed_users())

    if not all_users:
        logger.warning("订阅列表为空")
        return

    baseline_ts = parse_baseline_ts(BASELINE_DEFAULT)
    logger.info("基准时间: %s (Unix=%s)", BASELINE_DEFAULT, baseline_ts)
    logger.info("总订阅用户数: %d", len(all_users))

    cache = EphemeralCache(baseline_ts)
    fetcher = build_fetcher(config, cache)

    total_tweets = 0
    per_user_results: Dict[str, List[Dict]] = {}

    send_results: Dict[str, List[Dict]] = {}

    try:
        for username in all_users:
            logger.info("获取用户 @%s 的推文...", username)
            tweets = await fetch_for_user(fetcher, username, args.limit)
            tweets = [t for t in tweets if extract_unix_ts(t) > baseline_ts]
            if tweets:
                per_user_results[username] = tweets
                if args.send:
                    send_results[username] = tweets
                total_tweets += len(tweets)
                logger.info("@%s 获取到 %d 条推文", username, len(tweets))
            else:
                logger.info("@%s 没有符合条件的推文", username)

    finally:
        try:
            CFScraper.shutdown()
        except Exception as shutdown_err:
            logger.debug("关闭 CFScraper 时出错: %s", shutdown_err)

    print("\n" + "=" * 60)
    print(f"基准时间: {BASELINE_DEFAULT}")
    print(f"共 {len(per_user_results)} 个用户找到推文，总计 {total_tweets} 条")
    print("=" * 60)

    for username, tweets in per_user_results.items():
        print(f"\n@{username}: {len(tweets)} 条推文")
        for tweet in tweets:
            created_at = tweet.get('createdAt') or tweet.get('timestamp')
            text_preview = (tweet.get('text') or '').replace('\n', ' ')[:120]
            print(f"  - ID: {tweet.get('id')} | 时间: {created_at}")
            if text_preview:
                print(f"    文本: {text_preview}")
            if tweet.get('mediaEntities'):
                kinds = {m.get('type', 'unknown') for m in tweet['mediaEntities']}
                print(f"    媒体: {', '.join(sorted(kinds))}")

    if args.send and send_results:
        logger.info("开始发送推文到 Telegram 用于速度测试...")
        sender = TelegramSender(config)
        if sender.media_manager:
            sender.media_manager.concurrency = max(sender.media_manager.concurrency, 2)
            await sender.media_manager.start()
        converter = TwitterToTelegramConverter(
            max_video_size_mb=config.max_video_size_mb
        )

        if args.chat:
            target_chat = str(args.chat)
        elif config.admin_ids:
            target_chat = str(config.admin_ids[0])
        else:
            logger.error("未提供 chat_id 且配置中无 admin_ids，无法发送")
            return

        start_time = datetime.now()
        sent_count = 0

        await sender.send_notification(
            target_chat,
            (
                f"🧪 全量订阅推文测试\n"
                f"基准时间: {BASELINE_DEFAULT}\n"
                f"包含用户: {len(send_results)}\n"
                f"总推文: {total_tweets}"
            )
        )

        try:
            for username, tweets in send_results.items():
                for tweet in tweets:
                    try:
                        results = await converter.convert_async(tweet)
                        for result in results:
                            ok = await sender.send_tweet(target_chat, result)
                            if ok:
                                sent_count += 1
                        if args.sleep > 0:
                            await asyncio.sleep(args.sleep)
                    except Exception as send_err:
                        logger.error(f"发送 @{username} 推文失败: {send_err}")

        finally:
            await sender.flush_pending_uploads()

        duration = (datetime.now() - start_time).total_seconds()
        await sender.send_notification(
            target_chat,
            (
                f"✅ 推送完成\n"
                f"基准: {BASELINE_DEFAULT}\n"
                f"成功发送: {sent_count}\n"
                f"耗时: {duration:.1f} 秒"
            )
        )
        total_duration = (datetime.now() - script_start).total_seconds()
        await sender.send_notification(
            target_chat,
            (
                f"🕒 脚本总耗时: {total_duration:.1f} 秒\n"
                f"总推文: {total_tweets}"
            )
        )
        logger.info("发送完成，共成功发送 %d 条，耗时 %.1f 秒", sent_count, duration)

        await sender.shutdown()

    print("\n任务完成。")


if __name__ == "__main__":
    asyncio.run(main())
