"""媒体处理任务队列，异步工作线程用于大视频下载与压缩"""

import asyncio
import logging
from dataclasses import dataclass
from typing import Optional

from smart_media_downloader import SmartMediaDownloader, PreparedVideo

logger = logging.getLogger(__name__)


@dataclass
class MediaJob:
    video_url: str
    thumbnail_url: Optional[str]
    max_video_size: int
    enable_compression: bool
    future: asyncio.Future


@dataclass
class MediaResult:
    success: bool
    data: Optional[PreparedVideo] = None
    error: Optional[str] = None


class MediaProcessingManager:
    """管理后台媒体处理任务，避免主流程长时间阻塞"""

    def __init__(self, config, concurrency: int = 1):
        self.config = config
        self.concurrency = max(concurrency, 1)
        self._queue: asyncio.Queue[Optional[MediaJob]] = asyncio.Queue()
        self._workers = []
        self._started = False

    async def start(self):
        if self._started:
            return
        self._started = True
        for _ in range(self.concurrency):
            worker = asyncio.create_task(self._worker_loop())
            self._workers.append(worker)
        logger.info("媒体处理后台任务已启动，工作线程数量: %s", self.concurrency)

    async def stop(self):
        if not self._started:
            return
        for _ in self._workers:
            await self._queue.put(None)
        await asyncio.gather(*self._workers, return_exceptions=True)
        self._workers.clear()
        self._started = False
        logger.info("媒体处理后台任务已停止")

    async def submit(
        self,
        video_url: str,
        thumbnail_url: Optional[str],
        max_video_size: int,
        enable_compression: bool,
    ) -> MediaResult:
        if not self._started:
            await self.start()
        loop = asyncio.get_running_loop()
        future: asyncio.Future = loop.create_future()
        job = MediaJob(
            video_url=video_url,
            thumbnail_url=thumbnail_url,
            max_video_size=max_video_size,
            enable_compression=enable_compression,
            future=future
        )
        await self._queue.put(job)
        return await future

    async def _worker_loop(self):
        downloader = SmartMediaDownloader(self.config, temp_dir=self.config.video_download_dir)
        while True:
            job = await self._queue.get()
            if job is None:
                self._queue.task_done()
                break
            try:
                prepared = await downloader.prepare_video_for_telegram(
                    job.video_url,
                    job.thumbnail_url,
                    job.max_video_size,
                    enable_compression=job.enable_compression,
                )
                if not job.future.cancelled():
                    job.future.set_result(MediaResult(success=True, data=prepared))
            except Exception as exc:
                logger.error("媒体处理失败: %s", exc)
                if not job.future.cancelled():
                    job.future.set_result(MediaResult(success=False, error=str(exc)))
            finally:
                self._queue.task_done()
