import os
import asyncio
import logging
import signal
import sys
from datetime import datetime, date
from typing import Optional
from models import Config
from http_client import HTTPClient
from browser_client import BrowserClient
from parser import AvitoParser
from storage import Storage
from telegram_bot import TelegramBot

import io
import sys

if sys.platform == 'win32':
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8', errors='replace')
    sys.stderr = io.TextIOWrapper(sys.stderr.buffer, encoding='utf-8', errors='replace')

logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s',
    handlers=[
        logging.FileHandler('avito_parser.log', encoding='utf-8'),
        logging.StreamHandler(sys.stdout)
    ]
)

logger = logging.getLogger(__name__)


class AvitoParserService:
    def __init__(self, config: Config):
        self.config = config
        self.http_client: Optional[HTTPClient] = None
        self.browser_client: Optional[BrowserClient] = None
        self.parser = AvitoParser(config)
        self.storage = Storage(config)
        self.telegram_bot: Optional[TelegramBot] = None
        if config.telegram_bot_token:
            self.telegram_bot = TelegramBot(config.telegram_bot_token, config.telegram_chat_ids, self.storage)
        self.running = False
        self.last_count = 0

    async def start(self):
        self.running = True
        url = self.config.monitor_url or self.parser.get_catalog_url()
        logger.info(f"Starting parser for URL: {url}")
        
        if self.telegram_bot:
            await self.telegram_bot.initialize()
            if len(self.telegram_bot._all_chat_ids) == 0:
                logger.warning("WARNING: No Telegram users found! Send a message to the bot first to register your chat_id.")
                logger.warning("To get your chat_id, send /start to the bot or use @userinfobot")
            else:
                logger.info(f"Telegram bot ready with {len(self.telegram_bot._all_chat_ids)} users")
                test_msg = await self.telegram_bot.send_message(f"Parser started\nMonitoring: {url}")
                if not test_msg:
                    logger.error("Failed to send test message! Check bot token and chat permissions.")
        
        if self.config.use_browser:
            async with BrowserClient(self.config) as browser:
                self.browser_client = browser
                await self._run_parsing_loop()
        else:
            async with HTTPClient(self.config) as client:
                self.http_client = client
                await self._run_parsing_loop()

    async def _run_parsing_loop(self):
        update_counter = 0
        while self.running:
            try:
                await self._monitor_first_page()
                await asyncio.sleep(self.config.check_interval)
                
                update_counter += 1
                if self.telegram_bot and update_counter % 10 == 0:
                    await self.telegram_bot.update_users_list()
            except KeyboardInterrupt:
                logger.info("Received interrupt signal")
                self.running = False
                break
            except Exception as e:
                logger.error(f"Error in parsing loop: {e}", exc_info=True)
                await asyncio.sleep(self.config.retry_delay)

    async def _monitor_first_page(self):
        url = self.parser.get_catalog_url(1)
        
        if self.browser_client:
            html = await self.browser_client.get(url)
        elif self.http_client:
            html = await self.http_client.get(url)
        else:
            logger.error("No client available")
            return
            
        if not html:
            logger.warning(f"Failed to fetch page: {url}")
            return

        listings = self.parser.parse_catalog_page(html, url)
        if not listings:
            logger.warning(f"No listings found")
            return

        current_count = len(listings)
        logger.info(f"Found {current_count} listings on first page")

        # Filter listings to only include those posted today
        today = date.today()
        today_listings = [
            listing for listing in listings 
            if listing.published_at.date() == today
        ]
        
        logger.info(f"Listings posted today: {len(today_listings)} out of {current_count}")

        new_listings = await self.storage.get_new_listings(today_listings)
        
        if new_listings:
            logger.info(f"New listings detected: {len(new_listings)}")
            saved = await self.storage.save_listings(new_listings)
            
            for listing in new_listings:
                logger.info(f"  - {listing.title} ({listing.price} руб.) - {listing.url}")
                if self.telegram_bot:
                    success = await self.telegram_bot.send_listing(listing)
                    if not success:
                        logger.warning(f"Failed to send listing {listing.id} to Telegram")
                    await asyncio.sleep(0.1)
        
        if current_count != self.last_count:
            logger.info(f"Count changed: {self.last_count} -> {current_count}")
            self.last_count = current_count

    def stop(self):
        logger.info("Stopping parser service")
        self.running = False


async def main():
    config = Config(
        monitor_url="https://www.avito.ru/sankt-peterburg/telefony/mobile-ASgBAgICAUSwwQ2I_Dc",
        request_delay=0.1,
        check_interval=6.0,
        telegram_bot_token=os.environ["TELEGRAM_BOT_TOKEN"],
        telegram_chat_ids=[os.environ["TELEGRAM_CHAT_ID"]],  # Ваш chat_id
        use_browser=True
    )

    service = AvitoParserService(config)

    def signal_handler(sig, frame):
        logger.info("Received signal, shutting down...")
        service.stop()

    signal.signal(signal.SIGINT, signal_handler)
    signal.signal(signal.SIGTERM, signal_handler)

    try:
        await service.start()
    except Exception as e:
        logger.error(f"Fatal error: {e}", exc_info=True)
        sys.exit(1)


if __name__ == "__main__":
    asyncio.run(main())

