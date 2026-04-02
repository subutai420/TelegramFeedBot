"""Async HTTP feed downloader."""

import aiohttp
import structlog

log = structlog.get_logger()

TIMEOUT = aiohttp.ClientTimeout(total=60)
HEADERS = {"User-Agent": "FeedBot/1.0 (Google Shopping Feed Manager)"}


async def download_feed(url: str) -> bytes:
    """Download a feed from URL and return raw bytes.

    Args:
        url: The feed URL to download.

    Returns:
        Raw feed content as bytes.

    Raises:
        ValueError: If URL is empty.
        aiohttp.ClientError: On network errors.
    """
    if not url:
        raise ValueError("Source feed URL is not configured. Use /set_feed <url>.")

    log.info("feed_download_start", url=url)
    async with aiohttp.ClientSession(timeout=TIMEOUT, headers=HEADERS) as session:
        async with session.get(url) as response:
            response.raise_for_status()
            content = await response.read()
            log.info("feed_download_done", url=url, size_bytes=len(content))
            return content
