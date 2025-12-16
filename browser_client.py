import asyncio
import logging
from typing import Optional
from playwright.async_api import async_playwright, Browser, Page, BrowserContext
from models import Config

logger = logging.getLogger(__name__)


class BrowserClient:
    def __init__(self, config: Config):
        self.config = config
        self.playwright = None
        self.browser: Optional[Browser] = None
        self.context: Optional[BrowserContext] = None
        self.page: Optional[Page] = None

    async def __aenter__(self):
        self.playwright = await async_playwright().start()
        self.browser = await self.playwright.chromium.launch(
            headless=False,
            args=[
                '--no-sandbox',
                '--disable-setuid-sandbox',
                '--disable-dev-shm-usage',
                '--disable-accelerated-2d-canvas',
                '--disable-gpu',
                '--disable-blink-features=AutomationControlled',
            ]
        )
        
        self.context = await self.browser.new_context(
            viewport={'width': 1920, 'height': 1080},
            user_agent=self.config.user_agent,
            locale='ru-RU',
            timezone_id='Europe/Moscow',
            java_script_enabled=True,
            accept_downloads=False,
        )
        
        await self.context.add_init_script("""
            Object.defineProperty(navigator, 'webdriver', {
                get: () => undefined
            });
            
            window.chrome = {
                runtime: {}
            };
            
            Object.defineProperty(navigator, 'plugins', {
                get: () => [1, 2, 3, 4, 5]
            });
            
            Object.defineProperty(navigator, 'languages', {
                get: () => ['ru-RU', 'ru', 'en-US', 'en']
            });
        """)
        
        self.page = await self.context.new_page()
        
        await self.page.set_extra_http_headers({
            'Accept-Language': 'ru-RU,ru;q=0.9',
            'Accept': 'text/html,application/xhtml+xml,application/xml;q=0.9,image/avif,image/webp,*/*;q=0.8',
        })
        
        return self

    async def __aexit__(self, exc_type, exc_val, exc_tb):
        if self.page:
            await self.page.close()
        if self.context:
            await self.context.close()
        if self.browser:
            await self.browser.close()
        if self.playwright:
            await self.playwright.stop()

    async def get(self, url: str, retry: int = 0) -> Optional[str]:
        try:
            await self.page.goto(url, wait_until='networkidle', timeout=self.config.timeout * 1000)
            await asyncio.sleep(1)
            
            html = await self.page.content()
            return html
        except Exception as e:
            logger.warning(f"Error fetching {url} (retry {retry}): {e}")
            if retry < self.config.max_retries:
                await asyncio.sleep(self.config.retry_delay)
                return await self.get(url, retry + 1)
            return None

    async def get_cookies(self) -> list:
        if self.context:
            return await self.context.cookies()
        return []

    async def set_cookies(self, cookies: list):
        if self.context:
            await self.context.add_cookies(cookies)

