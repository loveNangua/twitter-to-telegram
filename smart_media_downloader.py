#!/usr/bin/env python3
"""
智能媒体下载器 - 自动判断是否需要下载视频并处理元数据

功能：
1. 检测视频大小和格式
2. 判断是否能直接通过URL发送到Telegram
3. 下载需要处理的视频
4. 使用ffmpeg添加/修复视频元数据
5. 通过自建Bot API发送大视频
"""

import asyncio
import aiohttp
import aiofiles
import logging
import subprocess
import shutil
from pathlib import Path
from typing import Optional, Dict, Tuple, Set
from dataclasses import dataclass, field

logger = logging.getLogger(__name__)


@dataclass
class VideoInfo:
    """视频信息"""
    url: str
    size_bytes: int
    duration_ms: int
    width: int = 0
    height: int = 0
    format: str = ""
    can_direct_send: bool = False
    needs_processing: bool = False


@dataclass
class PreparedVideo:
    """为Telegram发送准备的视频信息"""
    video_path: Path
    thumbnail_path: Optional[Path]
    send_as_document: bool
    duration: Optional[int]
    width: Optional[int]
    height: Optional[int]
    file_size: int
    cleanup_files: Set[Path] = field(default_factory=set)


class SmartMediaDownloader:
    """智能媒体下载器"""

    # Telegram限制
    TELEGRAM_VIDEO_SIZE_LIMIT = 50 * 1024 * 1024  # 50MB（官方API）
    LOCAL_BOT_API_VIDEO_LIMIT = 2000 * 1024 * 1024  # 2GB（本地Bot API）

    # 支持的视频格式
    SUPPORTED_FORMATS = ['mp4', 'mov', 'avi', 'mkv', 'webm']

    def __init__(self, config, temp_dir: str = "downloads"):
        self.config = config
        self.temp_dir = Path(temp_dir)
        self.temp_dir.mkdir(parents=True, exist_ok=True)

        # 检查ffmpeg是否可用
        self.ffmpeg_available = self._check_ffmpeg()
        if not self.ffmpeg_available:
            logger.warning("⚠️ ffmpeg未安装，视频元数据处理功能不可用")

        # 是否使用自建Bot API
        self.use_local_bot_api = getattr(config, 'use_local_bot_api', False)
        self.local_bot_api_url = getattr(config, 'local_bot_api_url', None)

        if self.use_local_bot_api:
            logger.info(f"✅ 使用自建Bot API: {self.local_bot_api_url}")
        else:
            logger.info("📡 使用官方Telegram API（50MB限制）")

    def _check_ffmpeg(self) -> bool:
        """检查ffmpeg是否可用"""
        return shutil.which('ffmpeg') is not None

    async def check_video_info(self, url: str) -> Optional[VideoInfo]:
        """
        检查视频信息（大小、格式等）

        Args:
            url: 视频URL

        Returns:
            VideoInfo对象，如果检查失败返回None
        """
        try:
            async with aiohttp.ClientSession() as session:
                # 发送HEAD请求获取文件大小
                headers = {
                    'User-Agent': 'Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36',
                    'Accept': '*/*',
                }

                async with session.head(url, headers=headers, timeout=aiohttp.ClientTimeout(total=10)) as response:
                    if response.status != 200:
                        logger.warning(f"HEAD请求失败 {response.status}: {url}")
                        return None

                    # 获取文件大小
                    content_length = response.headers.get('Content-Length')
                    if not content_length:
                        logger.warning(f"无法获取视频大小: {url}")
                        return None

                    size_bytes = int(content_length)
                    content_type = response.headers.get('Content-Type', '')

                    # 判断格式
                    video_format = self._detect_format(url, content_type)

                    # 判断是否能直接发送
                    can_direct_send = self._can_direct_send(size_bytes, video_format)

                    # 判断是否需要处理
                    needs_processing = size_bytes > self.TELEGRAM_VIDEO_SIZE_LIMIT or video_format not in ['mp4']

                    video_info = VideoInfo(
                        url=url,
                        size_bytes=size_bytes,
                        duration_ms=0,  # 需要下载后才能获取
                        format=video_format,
                        can_direct_send=can_direct_send,
                        needs_processing=needs_processing
                    )

                    logger.info(
                        f"视频信息: {size_bytes / 1024 / 1024:.1f}MB, "
                        f"格式: {video_format}, "
                        f"直接发送: {can_direct_send}, "
                        f"需要处理: {needs_processing}"
                    )

                    return video_info

        except Exception as e:
            logger.error(f"检查视频信息失败: {e}")
            return None

    def _detect_format(self, url: str, content_type: str) -> str:
        """检测视频格式"""
        # 优先从URL提取
        url_lower = url.lower()
        for fmt in self.SUPPORTED_FORMATS:
            if f'.{fmt}' in url_lower:
                return fmt

        # 从Content-Type提取
        if 'mp4' in content_type:
            return 'mp4'
        elif 'webm' in content_type:
            return 'webm'
        elif 'quicktime' in content_type or 'mov' in content_type:
            return 'mov'

        return 'unknown'

    def _can_direct_send(self, size_bytes: int, video_format: str) -> bool:
        """
        判断视频是否能直接通过URL发送

        规则：
        1. 小于50MB且格式为mp4 → 直接发送
        2. 大于50MB或格式不是mp4 → 需要下载处理
        """
        if self.use_local_bot_api:
            # 使用自建API，支持更大的文件
            return size_bytes <= self.LOCAL_BOT_API_VIDEO_LIMIT and video_format == 'mp4'
        else:
            # 使用官方API，50MB限制
            return size_bytes <= self.TELEGRAM_VIDEO_SIZE_LIMIT and video_format == 'mp4'

    async def download_video(self, url: str, filename: Optional[str] = None) -> Optional[Path]:
        """
        下载视频文件

        Args:
            url: 视频URL
            filename: 文件名（可选）

        Returns:
            下载的文件路径，失败返回None
        """
        try:
            if not filename:
                # 生成文件名
                import hashlib
                import time
                hash_name = hashlib.md5(url.encode()).hexdigest()[:8]
                timestamp = int(time.time())
                filename = f"video_{timestamp}_{hash_name}.mp4"

            file_path = self.temp_dir / filename

            logger.info(f"开始下载视频: {url}")

            async with aiohttp.ClientSession() as session:
                headers = {
                    'User-Agent': 'Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36',
                    'Accept': '*/*',
                }

                async with session.get(url, headers=headers, timeout=aiohttp.ClientTimeout(total=300)) as response:
                    if response.status != 200:
                        logger.error(f"下载失败 HTTP {response.status}: {url}")
                        return None

                    async with aiofiles.open(file_path, 'wb') as f:
                        async for chunk in response.content.iter_chunked(1024 * 1024):  # 1MB chunks
                            await f.write(chunk)

                    logger.info(f"✅ 视频下载完成: {file_path} ({file_path.stat().st_size / 1024 / 1024:.1f}MB)")
                    return file_path

        except Exception as e:
            logger.error(f"下载视频失败: {e}")
            if file_path and file_path.exists():
                file_path.unlink()
            return None

    async def download_thumbnail(self, url: str, filename: Optional[str] = None) -> Optional[Path]:
        """下载缩略图文件，返回本地路径"""
        try:
            if not filename:
                import hashlib
                import time
                hash_name = hashlib.md5(url.encode()).hexdigest()[:8]
                timestamp = int(time.time())
                filename = f"thumb_{timestamp}_{hash_name}.jpg"

            file_path = self.temp_dir / filename

            async with aiohttp.ClientSession() as session:
                headers = {
                    'User-Agent': 'Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36',
                    'Accept': 'image/*',
                }

                async with session.get(url, headers=headers, timeout=aiohttp.ClientTimeout(total=30)) as response:
                    if response.status != 200:
                        logger.warning(f"缩略图下载失败 HTTP {response.status}: {url}")
                        return None

                    async with aiofiles.open(file_path, 'wb') as f:
                        async for chunk in response.content.iter_chunked(65536):
                            await f.write(chunk)

            logger.debug(f"缩略图已保存: {file_path}")
            return file_path

        except Exception as e:
            logger.warning(f"下载缩略图失败: {e}")
            return None

    async def prepare_video_for_telegram(
        self,
        video_url: str,
        thumbnail_url: Optional[str],
        max_video_size: int,
        enable_compression: bool = True,
    ) -> PreparedVideo:
        """下载并处理视频，使其满足Telegram发送要求"""

        # 步骤1: 下载原始视频
        video_path = await self.download_video(video_url)
        if not video_path or not video_path.exists():
            raise RuntimeError("视频下载失败")

        cleanup_files: Set[Path] = {video_path}

        # 步骤2: 处理元数据
        processed_path = await self.process_video_metadata(video_path)
        if processed_path and processed_path.exists():
            video_path = processed_path
            cleanup_files.add(processed_path)

        # 步骤3: 获取视频信息
        video_details = await self.get_video_details(video_path)
        duration = int(video_details.get('duration', 0)) if video_details else None
        width = video_details.get('width', 0) if video_details else None
        height = video_details.get('height', 0) if video_details else None

        # 步骤4: 准备缩略图（尽量避开开头黑帧）
        thumbnail_path = None
        thumb_timestamp = 1
        if duration and duration > 3:
            # 取视频 10% 处，避免落在完全黑帧，确保不超过总时长
            thumb_timestamp = max(1, min(int(duration * 0.1), max(duration - 1, 1)))
        if self.ffmpeg_available:
            thumbnail_path = await self.generate_video_thumbnail(video_path, timestamp=thumb_timestamp)
            if thumbnail_path:
                cleanup_files.add(thumbnail_path)

        if not thumbnail_path and thumbnail_url:
            thumbnail_path = await self.download_thumbnail(thumbnail_url)
            if thumbnail_path:
                cleanup_files.add(thumbnail_path)

        file_size = video_path.stat().st_size
        send_as_document = False

        # 对于自建 Bot API，允许更大的上传尺寸（最高 2GB）
        effective_max_size = max_video_size
        if self.use_local_bot_api:
            effective_max_size = max(max_video_size, self.LOCAL_BOT_API_VIDEO_LIMIT)

        # 步骤5: 判断是否需要压缩
        if enable_compression and file_size > effective_max_size and self.ffmpeg_available:
            compressed_path = await self.compress_video_to_limit(
                video_path,
                effective_max_size,
                duration
            )
            if compressed_path and compressed_path.exists() and compressed_path.stat().st_size < file_size:
                cleanup_files.add(compressed_path)
                video_path = compressed_path
                file_size = video_path.stat().st_size
                # 压缩后重新生成缩略图（保持一致）
                if self.ffmpeg_available:
                    new_thumb = await self.generate_video_thumbnail(video_path, timestamp=thumb_timestamp)
                    if new_thumb:
                        cleanup_files.add(new_thumb)
                        thumbnail_path = new_thumb

        if file_size > effective_max_size:
            send_as_document = True

        return PreparedVideo(
            video_path=video_path,
            thumbnail_path=thumbnail_path,
            send_as_document=send_as_document,
            duration=duration,
            width=width,
            height=height,
            file_size=file_size,
            cleanup_files=cleanup_files,
        )

    async def generate_video_thumbnail(
        self,
        video_path: Path,
        timestamp: int = 1,
        width: int = 320,
    ) -> Optional[Path]:
        """使用ffmpeg从视频生成缩略图，满足Telegram的大小要求"""
        if not self.ffmpeg_available:
            return None

        output_path = self.temp_dir / (video_path.stem + "_thumb.jpg")

        cmd = [
            'ffmpeg',
            '-hide_banner',
            '-loglevel', 'error',
            '-y',
            '-ss', str(timestamp),
            '-i', str(video_path),
            '-frames:v', '1',
            '-vf', f'scale={width}:-1:flags=lanczos',
            '-q:v', '4',
            str(output_path)
        ]

        proc = await asyncio.create_subprocess_exec(*cmd)
        await proc.wait()

        if proc.returncode != 0 or not output_path.exists():
            logger.warning("缩略图生成失败，ffmpeg 返回码 %s", proc.returncode)
            return None

        # Telegram 要求缩略图 <= 200KB；如果超出则再次压缩
        try:
            if output_path.stat().st_size > 200 * 1024:
                reduce_cmd = [
                    'ffmpeg',
                    '-hide_banner',
                    '-loglevel', 'error',
                    '-y',
                    '-i', str(output_path),
                    '-vf', f'scale={width}:-1:flags=lanczos',
                    '-q:v', '8',
                    str(output_path)
                ]
                proc = await asyncio.create_subprocess_exec(*reduce_cmd)
                await proc.wait()
                if proc.returncode != 0:
                    logger.warning("缩略图压缩失败，ffmpeg 返回码 %s", proc.returncode)
        except Exception as e:
            logger.warning(f"缩略图压缩检查异常: {e}")

        return output_path

    async def compress_video_to_limit(
        self,
        video_path: Path,
        target_size_bytes: int,
        duration_seconds: Optional[int] = None,
    ) -> Optional[Path]:
        """使用ffmpeg压缩视频，使其尽量不超过目标大小"""
        if not self.ffmpeg_available:
            logger.warning("ffmpeg 不可用，无法压缩视频")
            return None

        if duration_seconds is None or duration_seconds <= 0:
            logger.warning("无法获取视频时长，跳过压缩")
            return None

        # 预留音频码率 128kbps
        audio_bitrate = 128_000
        target_bits = target_size_bytes * 8
        video_bitrate = max(int(target_bits / duration_seconds - audio_bitrate), 250_000)

        output_path = video_path.with_name(video_path.stem + "_compressed.mp4")

        cmd = [
            'ffmpeg',
            '-hide_banner',
            '-loglevel', 'error',
            '-y',
            '-i', str(video_path),
            '-vf', r'scale=min(1280\,iw):-2',
            '-c:v', 'libx264',
            '-preset', 'slow',
            '-b:v', str(video_bitrate),
            '-maxrate', str(int(video_bitrate * 1.2)),
            '-bufsize', str(int(video_bitrate * 2)),
            '-profile:v', 'high',
            '-pix_fmt', 'yuv420p',
            '-c:a', 'aac',
            '-b:a', '128k',
            str(output_path)
        ]

        logger.info(
            "压缩视频，目标大小 %.1fMB，估算视频码率 %.1fMbps",
            target_size_bytes / 1024 / 1024,
            video_bitrate / 1_000_000
        )

        proc = await asyncio.create_subprocess_exec(*cmd)
        await proc.wait()

        if proc.returncode != 0 or not output_path.exists():
            logger.error("视频压缩失败，ffmpeg 返回码 %s", proc.returncode)
            return None

        size_mb = output_path.stat().st_size / 1024 / 1024
        logger.info("压缩后视频大小 %.1fMB", size_mb)

        if output_path.stat().st_size > target_size_bytes:
            logger.warning("压缩后仍超过限制，大小 %.1fMB", size_mb)
        return output_path

    async def process_video_metadata(self, video_path: Path) -> Optional[Path]:
        """
        处理视频元数据，确保Telegram兼容性

        使用ffmpeg添加必要的元数据：
        - moov atom位置优化（fast start）
        - 视频编解码器信息
        - 时长和分辨率信息

        Args:
            video_path: 视频文件路径

        Returns:
            处理后的视频路径，失败返回None
        """
        if not self.ffmpeg_available:
            logger.warning("ffmpeg不可用，跳过元数据处理")
            return video_path

        try:
            output_path = video_path.parent / f"{video_path.stem}_processed{video_path.suffix}"

            logger.info(f"开始处理视频元数据: {video_path.name}")

            # ffmpeg命令：
            # -movflags faststart: 优化流媒体播放（将moov atom移到文件开头）
            # -c copy: 不重新编码，只修改容器
            # -metadata: 添加元数据
            cmd = [
                'ffmpeg',
                '-i', str(video_path),
                '-c', 'copy',  # 复制编解码器，不重新编码
                '-movflags', 'faststart',  # 优化流媒体
                '-metadata', 'title=Twitter Video',
                '-y',  # 覆盖已存在的文件
                str(output_path)
            ]

            # 执行ffmpeg
            process = await asyncio.create_subprocess_exec(
                *cmd,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE
            )

            stdout, stderr = await process.communicate()

            if process.returncode == 0:
                logger.info(f"✅ 元数据处理完成: {output_path.name}")

                # 删除原文件，重命名处理后的文件
                video_path.unlink()
                output_path.rename(video_path)

                return video_path
            else:
                logger.error(f"ffmpeg处理失败: {stderr.decode()}")
                if output_path.exists():
                    output_path.unlink()
                return video_path  # 返回原文件

        except Exception as e:
            logger.error(f"处理视频元数据失败: {e}")
            return video_path  # 返回原文件

    async def get_video_details(self, video_path: Path) -> Dict:
        """
        使用ffprobe获取视频详细信息

        Args:
            video_path: 视频文件路径

        Returns:
            包含视频详细信息的字典
        """
        if not self.ffmpeg_available:
            return {}

        try:
            cmd = [
                'ffprobe',
                '-v', 'quiet',
                '-print_format', 'json',
                '-show_format',
                '-show_streams',
                str(video_path)
            ]

            process = await asyncio.create_subprocess_exec(
                *cmd,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE
            )

            stdout, stderr = await process.communicate()

            if process.returncode == 0:
                import json
                data = json.loads(stdout.decode())

                # 提取视频信息
                video_stream = next((s for s in data.get('streams', []) if s.get('codec_type') == 'video'), None)
                format_info = data.get('format', {})

                if video_stream:
                    return {
                        'width': video_stream.get('width', 0),
                        'height': video_stream.get('height', 0),
                        'duration': float(format_info.get('duration', 0)),
                        'size': int(format_info.get('size', 0)),
                        'codec': video_stream.get('codec_name', ''),
                        'bitrate': int(format_info.get('bit_rate', 0))
                    }

            return {}

        except Exception as e:
            logger.error(f"获取视频详细信息失败: {e}")
            return {}

    def cleanup_temp_files(self):
        """清理临时文件"""
        try:
            if self.temp_dir.exists():
                for file in self.temp_dir.glob('*'):
                    try:
                        if file.is_file():
                            file.unlink()
                    except Exception as e:
                        logger.debug(f"删除临时文件失败 {file}: {e}")

                logger.info("✅ 临时文件已清理")
        except Exception as e:
            logger.error(f"清理临时文件失败: {e}")
