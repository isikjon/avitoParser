import aiohttp
import asyncio
import logging
from typing import Optional, List, Set
from models import Listing

logger = logging.getLogger(__name__)


class TelegramBot:
    def __init__(self, bot_token: str, chat_ids: List[str], storage=None):
        self.bot_token = bot_token
        self.chat_ids = chat_ids if isinstance(chat_ids, list) else [chat_ids] if chat_ids else []
        self.storage = storage
        self.api_url = f"https://api.telegram.org/bot{bot_token}"
        self._all_chat_ids: Set[str] = set()

    async def initialize(self):
        self._all_chat_ids.update(self.chat_ids)
        await self._fetch_all_users()
        if self.storage:
            db_users = await self.storage.get_all_telegram_users()
            self._all_chat_ids.update(db_users)
        self._all_chat_ids.update(self.chat_ids)
        logger.info(f"Initialized with {len(self._all_chat_ids)} total users: {list(self._all_chat_ids)}")

    async def _fetch_all_users(self):
        try:
            async with aiohttp.ClientSession() as session:
                url = f"{self.api_url}/getUpdates"
                offset = 0
                all_updates = []
                
                while True:
                    params = {'offset': offset, 'timeout': 1}
                    async with session.get(url, params=params, timeout=aiohttp.ClientTimeout(total=10)) as response:
                        if response.status == 200:
                            data = await response.json()
                            if data.get('ok'):
                                updates = data.get('result', [])
                                if not updates:
                                    break
                                all_updates.extend(updates)
                                offset = max(update.get('update_id', 0) for update in updates) + 1
                            else:
                                break
                        else:
                            break
                
                for update in all_updates:
                    message = update.get('message') or update.get('edited_message') or update.get('callback_query', {}).get('message')
                    if message:
                        chat = message.get('chat', {})
                        chat_id = str(chat.get('id'))
                        if chat_id:
                            self._all_chat_ids.add(chat_id)
                            if self.storage:
                                await self.storage.save_telegram_user(
                                    chat_id=chat_id,
                                    username=chat.get('username'),
                                    first_name=chat.get('first_name') or message.get('from', {}).get('first_name'),
                                    last_name=chat.get('last_name') or message.get('from', {}).get('last_name')
                                )
                
                logger.info(f"Fetched {len(self._all_chat_ids)} users from getUpdates")
        except Exception as e:
            logger.error(f"Error fetching users: {e}")

    async def update_users_list(self):
        await self._fetch_all_users()
        if self.storage:
            db_users = await self.storage.get_all_telegram_users()
            self._all_chat_ids.update(db_users)
        self._all_chat_ids.update(self.chat_ids)

    async def send_listing(self, listing: Listing) -> bool:
        if not self.bot_token:
            return False

        if not self._all_chat_ids:
            await self.update_users_list()

        if not self._all_chat_ids:
            logger.warning("No users found to send message")
            return False

        price_text = f"{listing.price:,} ₽" if listing.price else "Цена не указана"
        location_text = f"📍 {listing.location}" if listing.location else ""
        
        message = f"🆕 <b>Новое объявление</b>\n\n"
        message += f"📱 <b>{listing.title}</b>\n"
        message += f"💰 {price_text}\n"
        if location_text:
            message += f"{location_text}\n"
        message += f"🔗 <a href='{listing.url}'>Открыть на Avito</a>"

        chat_ids_list = list(self._all_chat_ids)
        results = await asyncio.gather(*[
            self._send_to_chat(chat_id, message) for chat_id in chat_ids_list
        ], return_exceptions=True)
        
        success_count = sum(1 for r in results if r is True)
        if success_count > 0:
            logger.info(f"Successfully sent listing {listing.id} to {success_count}/{len(chat_ids_list)} chats")
        else:
            logger.error(f"Failed to send listing {listing.id} to any of {len(chat_ids_list)} chats. Check chat_ids and bot permissions.")
        return success_count > 0

    async def _send_to_chat(self, chat_id: str, message: str) -> bool:
        try:
            async with aiohttp.ClientSession() as session:
                async with session.post(
                    f"{self.api_url}/sendMessage",
                    json={
                        "chat_id": chat_id,
                        "text": message,
                        "parse_mode": "HTML",
                        "disable_web_page_preview": False
                    },
                    timeout=aiohttp.ClientTimeout(total=10)
                ) as response:
                    response_data = await response.json()
                    if response.status == 200 and response_data.get('ok'):
                        logger.info(f"Successfully sent message to chat_id {chat_id}")
                        return True
                    else:
                        error_desc = response_data.get('description', 'Unknown error')
                        logger.error(f"Failed to send to chat_id {chat_id}: {error_desc}")
                        if any(x in error_desc.lower() for x in ["chat not found", "blocked", "bot was blocked", "user is deactivated", "chat_id is empty"]):
                            self._all_chat_ids.discard(chat_id)
                            logger.warning(f"Removed chat_id {chat_id} from list: {error_desc}")
                        return False
        except Exception as e:
            logger.warning(f"Error sending to {chat_id}: {e}")
            return False

    async def send_message(self, text: str) -> bool:
        if not self.bot_token:
            return False

        if not self._all_chat_ids:
            await self.update_users_list()

        if not self._all_chat_ids:
            logger.warning("No users found to send message")
            return False

        chat_ids_list = list(self._all_chat_ids)
        results = await asyncio.gather(*[
            self._send_to_chat(chat_id, text) for chat_id in chat_ids_list
        ], return_exceptions=True)
        
        return any(r is True for r in results)

