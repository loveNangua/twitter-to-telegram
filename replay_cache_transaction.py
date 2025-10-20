#!/usr/bin/env python3
"""调试脚本：尝试复现 SQLite transaction error"""

import asyncio
import sqlite3


def start_transaction(conn, label="main"):
    print(f"[{label}] begin")
    conn.execute("BEGIN IMMEDIATE TRANSACTION")


def commit(conn, label="main"):
    print(f"[{label}] commit")
    conn.commit()


async def main():
    conn = sqlite3.connect('tweet_cache.db', isolation_level=None)
    try:
        start_transaction(conn, "outer")
        await asyncio.sleep(0.1)
        conn.execute("BEGIN IMMEDIATE TRANSACTION")
    except Exception as e:
        print("error:", e)
    finally:
        commit(conn, "outer")
        conn.close()

if __name__ == "__main__":
    asyncio.run(main())
