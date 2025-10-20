FROM python:3.11-slim

# 设置工作目录
WORKDIR /app

# 设置环境变量
ENV PYTHONUNBUFFERED=1
ENV TZ=Asia/Shanghai

# 安装系统依赖（如果需要 ffmpeg 处理视频）
RUN apt-get update && \
    apt-get install -y --no-install-recommends \
    tzdata \
    && rm -rf /var/lib/apt/lists/*

# 复制依赖文件
COPY requirements.txt .

# 安装 Python 依赖
RUN pip install --no-cache-dir -r requirements.txt

# 复制项目文件
COPY bot_main.py .
COPY bot_config.py .
COPY telegram_bot.py .
COPY telegram_sender.py .
COPY twitter_fetcher.py .
COPY TwitterToTelegramConverter.py .
COPY subscription_manager.py .
COPY media_worker.py .
COPY smart_media_downloader.py .
COPY test_fetch_and_send.py .

# 创建必要的目录
RUN mkdir -p /app/temp_media /app/downloads /app/data

# 数据卷（数据库和配置文件存放在这里）
VOLUME ["/app/data"]

# 默认命令
CMD ["python", "bot_main.py"]
