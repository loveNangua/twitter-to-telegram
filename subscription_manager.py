import json
import logging
import sqlite3
from typing import List, Set, Dict
from pathlib import Path

logger = logging.getLogger(__name__)


class SubscriptionManager:
    """订阅管理器，支持JSON与SQLite两种后端"""
    
    def __init__(self, data_file: str = "subscriptions.json"):
        self.data_file = Path(data_file)
        self.use_sqlite = self.data_file.suffix.lower() in {'.db', '.sqlite', '.sqlite3'}
        self.subscriptions: Dict[str, Set[str]] = {}
        if self.use_sqlite:
            self._init_sqlite()
        else:
            self.load_subscriptions()

    # ---------- SQLite 后端 ----------
    def _init_sqlite(self):
        self.conn = sqlite3.connect(self.data_file)
        self.conn.execute("PRAGMA journal_mode=WAL;")
        self.conn.execute("PRAGMA synchronous=NORMAL;")
        self.conn.execute(
            """
            CREATE TABLE IF NOT EXISTS subscriptions (
                chat_id TEXT NOT NULL,
                username TEXT NOT NULL,
                added_at INTEGER DEFAULT (strftime('%s','now')),
                UNIQUE(chat_id, username)
            )
            """
        )
        self.conn.execute("CREATE INDEX IF NOT EXISTS idx_sub_chat ON subscriptions(chat_id);")
        self.conn.execute("CREATE INDEX IF NOT EXISTS idx_sub_user ON subscriptions(username);")
        self.conn.commit()
    
    def load_subscriptions(self):
        """从文件加载订阅数据"""
        if self.data_file.exists():
            try:
                with open(self.data_file, 'r', encoding='utf-8') as f:
                    data = json.load(f)
                    # 将列表转换为集合
                    self.subscriptions = {
                        chat_id: set(users) 
                        for chat_id, users in data.items()
                    }
                logger.info(f"加载了 {len(self.subscriptions)} 个群聊的订阅数据")
            except Exception as e:
                logger.error(f"加载订阅数据失败: {e}")
                self.subscriptions = {}
        else:
            self.subscriptions = {}
    
    def save_subscriptions(self):
        """保存订阅数据到文件"""
        if self.use_sqlite:
            return  # SQLite 实时写入，无需整体保存
        try:
            data = {chat_id: list(users) for chat_id, users in self.subscriptions.items()}
            with open(self.data_file, 'w', encoding='utf-8') as f:
                json.dump(data, f, ensure_ascii=False, indent=2)
            logger.info("订阅数据已保存")
        except Exception as e:
            logger.error(f"保存订阅数据失败: {e}")
    
    def add_subscriptions(self, chat_id: str, usernames: List[str]) -> Dict[str, List[str]]:
        """添加订阅"""
        chat_id = str(chat_id)
        # 清理用户名（移除@符号，转小写）
        cleaned_usernames = [
            username.replace('@', '').lower().strip() 
            for username in usernames if username.strip()
        ]
        
        # 记录新增和已存在的用户
        already_subscribed = []
        newly_subscribed = []
        
        if self.use_sqlite:
            cur = self.conn.cursor()
            for username in cleaned_usernames:
                try:
                    cur.execute(
                        "INSERT OR IGNORE INTO subscriptions(chat_id, username) VALUES (?, ?)",
                        (chat_id, username)
                    )
                    if cur.rowcount == 0:
                        already_subscribed.append(username)
                    else:
                        newly_subscribed.append(username)
                except Exception as e:
                    logger.error(f"添加订阅失败: {e}")
            self.conn.commit()
        else:
            if chat_id not in self.subscriptions:
                self.subscriptions[chat_id] = set()
            for username in cleaned_usernames:
                if username in self.subscriptions[chat_id]:
                    already_subscribed.append(username)
                else:
                    self.subscriptions[chat_id].add(username)
                    newly_subscribed.append(username)
            self.save_subscriptions()
        
        return {
            'newly_subscribed': newly_subscribed,
            'already_subscribed': already_subscribed
        }
    
    def remove_subscriptions(self, chat_id: str, usernames: List[str]) -> Dict[str, List[str]]:
        """移除订阅"""
        chat_id = str(chat_id)
        # 清理用户名
        cleaned_usernames = [
            username.replace('@', '').lower().strip() 
            for username in usernames if username.strip()
        ]
        
        removed = []
        not_found = []
        if self.use_sqlite:
            cur = self.conn.cursor()
            for username in cleaned_usernames:
                cur.execute(
                    "DELETE FROM subscriptions WHERE chat_id=? AND username=?",
                    (chat_id, username)
                )
                if cur.rowcount > 0:
                    removed.append(username)
                else:
                    not_found.append(username)
            self.conn.commit()
        else:
            if chat_id not in self.subscriptions:
                return {
                    'removed': [],
                    'not_found': [u.replace('@', '').lower().strip() for u in usernames]
                }
            for username in cleaned_usernames:
                if username in self.subscriptions[chat_id]:
                    self.subscriptions[chat_id].remove(username)
                    removed.append(username)
                else:
                    not_found.append(username)
            if not self.subscriptions[chat_id]:
                del self.subscriptions[chat_id]
            self.save_subscriptions()
        
        return {
            'removed': removed,
            'not_found': not_found
        }
    
    def get_subscriptions(self, chat_id: str) -> List[str]:
        """获取某个群聊的订阅列表"""
        chat_id = str(chat_id)
        if self.use_sqlite:
            cur = self.conn.cursor()
            cur.execute("SELECT username FROM subscriptions WHERE chat_id=? ORDER BY username", (chat_id,))
            return [row[0] for row in cur.fetchall()]
        return sorted(list(self.subscriptions.get(chat_id, [])))
    
    def get_all_subscribed_users(self) -> Set[str]:
        """获取所有被订阅的用户（去重）"""
        if self.use_sqlite:
            cur = self.conn.cursor()
            cur.execute("SELECT DISTINCT username FROM subscriptions")
            return {row[0] for row in cur.fetchall()}
        all_users = set()
        for users in self.subscriptions.values():
            all_users.update(users)
        return all_users
    
    def get_chats_for_user(self, username: str) -> List[str]:
        """获取订阅了某个用户的所有群聊"""
        username = username.replace('@', '').lower().strip()
        if self.use_sqlite:
            cur = self.conn.cursor()
            cur.execute("SELECT chat_id FROM subscriptions WHERE username=?", (username,))
            return [row[0] for row in cur.fetchall()]
        chats = []
        for chat_id, users in self.subscriptions.items():
            if username in users:
                chats.append(chat_id)
        return chats
    
    def get_subscription_stats(self) -> Dict:
        """获取订阅统计信息"""
        if self.use_sqlite:
            cur = self.conn.cursor()
            cur.execute("SELECT COUNT(DISTINCT chat_id), COUNT(DISTINCT username), COUNT(*) FROM subscriptions")
            total_chats, total_unique_users, total_subscriptions = cur.fetchone()
        else:
            total_chats = len(self.subscriptions)
            total_unique_users = len(self.get_all_subscribed_users())
            total_subscriptions = sum(len(users) for users in self.subscriptions.values())
        
        return {
            'total_chats': total_chats,
            'total_unique_users': total_unique_users,
            'total_subscriptions': total_subscriptions,
            'avg_subscriptions_per_chat': total_subscriptions / total_chats if total_chats > 0 else 0
        }
