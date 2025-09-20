#!/bin/bash
# 自动设置代理并启动 Bot

export HTTPS_PROXY=http://127.0.0.1:6152
export HTTP_PROXY=http://127.0.0.1:6152
export ALL_PROXY=http://127.0.0.1:6152

echo "使用代理: $HTTPS_PROXY"
echo "启动 Telegram Bot..."

./venv/bin/python bot_main.py
