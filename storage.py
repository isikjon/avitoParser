import sqlite3
import json
import asyncio
from typing import List, Optional, Set
from datetime import datetime
import logging
from models import Listing, Config

logger = logging.getLogger(__name__)


class Storage:
    def __init__(self, config: Config):
        self.config = config
        self.db_path = config.db_path
        self.lock = asyncio.Lock()
        self._init_db()

    def _init_db(self):
        conn = sqlite3.connect(self.db_path, check_same_thread=False)
        cursor = conn.cursor()
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS listings (
                id TEXT PRIMARY KEY,
                title TEXT NOT NULL,
                price INTEGER,
                url TEXT NOT NULL,
                published_at TEXT NOT NULL,
                location TEXT,
                category TEXT NOT NULL,
                region TEXT NOT NULL,
                additional_params TEXT,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            )
        """)
        cursor.execute("""
            CREATE INDEX IF NOT EXISTS idx_category_region 
            ON listings(category, region)
        """)
        cursor.execute("""
            CREATE INDEX IF NOT EXISTS idx_published_at 
            ON listings(published_at)
        """)
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS telegram_users (
                chat_id TEXT PRIMARY KEY,
                username TEXT,
                first_name TEXT,
                last_name TEXT,
                added_at TEXT NOT NULL,
                last_activity TEXT
            )
        """)
        conn.commit()
        conn.close()

    async def get_existing_ids(self) -> Set[str]:
        async with self.lock:
            def _get_ids():
                conn = sqlite3.connect(self.db_path, check_same_thread=False)
                cursor = conn.cursor()
                try:
                    if self.config.monitor_url:
                        cursor.execute("SELECT id FROM listings")
                    else:
                        category = self.config.category or ""
                        region = self.config.region or ""
                        cursor.execute("SELECT id FROM listings WHERE category = ? AND region = ?", 
                                     (category, region))
                    ids = {row[0] for row in cursor.fetchall()}
                    return ids
                finally:
                    conn.close()
            
            loop = asyncio.get_event_loop()
            return await loop.run_in_executor(None, _get_ids)

    async def save_listings(self, listings: List[Listing]) -> List[Listing]:
        if not listings:
            return []

        async with self.lock:
            def _save_listings():
                conn = sqlite3.connect(self.db_path, check_same_thread=False)
                cursor = conn.cursor()
                new_listings = []
                try:
                    for listing in listings:
                        try:
                            cursor.execute("""
                                INSERT OR REPLACE INTO listings 
                                (id, title, price, url, published_at, location, category, region, 
                                 additional_params, created_at, updated_at)
                                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                            """, (
                                listing.id,
                                listing.title,
                                listing.price,
                                str(listing.url),
                                listing.published_at.isoformat(),
                                listing.location,
                                listing.category,
                                listing.region,
                                json.dumps(listing.additional_params, ensure_ascii=False) if listing.additional_params else None,
                                listing.created_at.isoformat(),
                                datetime.now().isoformat()
                            ))
                            new_listings.append(listing)
                        except Exception as e:
                            logger.error(f"Error saving listing {listing.id}: {e}")
                    conn.commit()
                    return new_listings
                finally:
                    conn.close()
            
            loop = asyncio.get_event_loop()
            return await loop.run_in_executor(None, _save_listings)

    async def get_new_listings(self, listings: List[Listing]) -> List[Listing]:
        existing_ids = await self.get_existing_ids()
        new_listings = [l for l in listings if l.id not in existing_ids]
        return new_listings

    async def get_listings_count(self) -> int:
        async with self.lock:
            def _get_count():
                conn = sqlite3.connect(self.db_path, check_same_thread=False)
                cursor = conn.cursor()
                try:
                    if self.config.monitor_url:
                        cursor.execute("SELECT COUNT(*) FROM listings")
                    else:
                        category = self.config.category or ""
                        region = self.config.region or ""
                        cursor.execute("SELECT COUNT(*) FROM listings WHERE category = ? AND region = ?",
                                     (category, region))
                    count = cursor.fetchone()[0]
                    return count
                finally:
                    conn.close()
            
            loop = asyncio.get_event_loop()
            return await loop.run_in_executor(None, _get_count)

    async def save_telegram_user(self, chat_id: str, username: Optional[str] = None, 
                                 first_name: Optional[str] = None, last_name: Optional[str] = None):
        async with self.lock:
            def _save_user():
                conn = sqlite3.connect(self.db_path, check_same_thread=False)
                cursor = conn.cursor()
                try:
                    cursor.execute("""
                        INSERT OR REPLACE INTO telegram_users 
                        (chat_id, username, first_name, last_name, added_at, last_activity)
                        VALUES (?, ?, ?, ?, ?, ?)
                    """, (
                        chat_id,
                        username,
                        first_name,
                        last_name,
                        datetime.now().isoformat(),
                        datetime.now().isoformat()
                    ))
                    conn.commit()
                finally:
                    conn.close()
            
            loop = asyncio.get_event_loop()
            await loop.run_in_executor(None, _save_user)

    async def get_all_telegram_users(self) -> List[str]:
        async with self.lock:
            def _get_users():
                conn = sqlite3.connect(self.db_path, check_same_thread=False)
                cursor = conn.cursor()
                try:
                    cursor.execute("SELECT chat_id FROM telegram_users")
                    chat_ids = [row[0] for row in cursor.fetchall()]
                    return chat_ids
                finally:
                    conn.close()
            
            loop = asyncio.get_event_loop()
            return await loop.run_in_executor(None, _get_users)

