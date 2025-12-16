import asyncio
import aiohttp
from typing import Optional, Dict, Any
from datetime import datetime, timedelta
import logging
from models import Config

logger = logging.getLogger(__name__)


class HTTPClient:
    def __init__(self, config: Config):
        self.config = config
        self.session: Optional[aiohttp.ClientSession] = None
        self.last_request_time: Optional[datetime] = None
        self.request_lock = asyncio.Lock()

    async def __aenter__(self):
        timeout = aiohttp.ClientTimeout(total=self.config.timeout)
        headers = {
            "User-Agent": self.config.user_agent,
            "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,image/avif,image/webp,image/apng,*/*;q=0.8",
            "Accept-Language": "ru-RU,ru;q=0.9,en-US;q=0.8,en;q=0.7",
            "Accept-Encoding": "gzip, deflate, br, zstd",
            "Connection": "keep-alive",
            "Upgrade-Insecure-Requests": "1",
            "Sec-Fetch-Dest": "document",
            "Sec-Fetch-Mode": "navigate",
            "Sec-Fetch-Site": "none",
            "Sec-Fetch-User": "?1",
            "Cache-Control": "max-age=0",
            "DNT": "1",
        }
        cookie_jar = aiohttp.CookieJar(unsafe=True)
        self.session = aiohttp.ClientSession(
            timeout=timeout,
            headers=headers,
            cookie_jar=cookie_jar,
            connector=aiohttp.TCPConnector(limit=20, limit_per_host=10, ttl_dns_cache=300)
        )
        return self

    async def __aexit__(self, exc_type, exc_val, exc_tb):
        if self.session:
            await self.session.close()

    async def _wait_for_rate_limit(self):
        async with self.request_lock:
            if self.last_request_time:
                elapsed = (datetime.now() - self.last_request_time).total_seconds()
                if elapsed < self.config.request_delay:
                    wait_time = self.config.request_delay - elapsed
                    await asyncio.sleep(wait_time)
            self.last_request_time = datetime.now()

    async def get(self, url: str, params: Optional[Dict[str, Any]] = None, retry: int = 0) -> Optional[str]:
        await self._wait_for_rate_limit()

        try:
            async with self.session.get(url, params=params, allow_redirects=True) as response:
                if response.status == 200:
                    return await response.text()
                elif response.status == 429:
                    wait_time = self.config.retry_delay * (retry + 1)
                    logger.warning(f"Rate limit hit, waiting {wait_time}s")
                    await asyncio.sleep(wait_time)
                    if retry < self.config.max_retries:
                        return await self.get(url, params, retry + 1)
                elif response.status in (500, 502, 503, 504):
                    if retry < self.config.max_retries:
                        await asyncio.sleep(self.config.retry_delay)
                        return await self.get(url, params, retry + 1)
                else:
                    logger.error(f"HTTP {response.status} for {url}")
                    return None
        except asyncio.TimeoutError:
            logger.warning(f"Timeout for {url}, retry {retry}")
            if retry < self.config.max_retries:
                await asyncio.sleep(self.config.retry_delay)
                return await self.get(url, params, retry + 1)
        except Exception as e:
            logger.error(f"Error fetching {url}: {e}")
            if retry < self.config.max_retries:
                await asyncio.sleep(self.config.retry_delay)
                return await self.get(url, params, retry + 1)
        return None

    async def get_json(self, url: str, params: Optional[Dict[str, Any]] = None) -> Optional[Dict[str, Any]]:
        await self._wait_for_rate_limit()

        try:
            async with self.session.get(url, params=params, allow_redirects=True) as response:
                if response.status == 200:
                    return await response.json()
                elif response.status == 429:
                    wait_time = self.config.retry_delay
                    logger.warning(f"Rate limit hit, waiting {wait_time}s")
                    await asyncio.sleep(wait_time)
                    return await self.get_json(url, params)
                else:
                    logger.error(f"HTTP {response.status} for {url}")
                    return None
        except Exception as e:
            logger.error(f"Error fetching JSON {url}: {e}")
        return None

