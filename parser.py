import re
import json
from datetime import datetime, timedelta
from typing import List, Optional, Dict, Any
from urllib.parse import urljoin
import logging
from selectolax.parser import HTMLParser
from models import Listing, Config

logger = logging.getLogger(__name__)


class AvitoParser:
    def __init__(self, config: Config):
        self.config = config
        self.base_url = config.base_url

    def parse_catalog_page(self, html: str, page_url: str) -> List[Listing]:
        listings = []
        try:
            tree = HTMLParser(html)
            items = tree.css("div[data-marker='item'], div.iva-item-content-fRmzq")
            
            for item in items:
                try:
                    listing = self._parse_listing_item(item, page_url)
                    if listing:
                        listings.append(listing)
                except Exception as e:
                    logger.debug(f"Error parsing item: {e}")
                    continue
        except Exception as e:
            logger.error(f"Error parsing catalog page: {e}")
        
        return listings

    def _parse_listing_item(self, item, page_url: str) -> Optional[Listing]:
        try:
            link_elem = item.css_first("a[data-marker='item-title'], a[data-marker='item-photo-sliderLink']")
            if not link_elem:
                return None

            href = link_elem.attributes.get("href", "")
            if not href:
                return None

            full_url = urljoin(self.base_url, href)
            listing_id = self._extract_id_from_url(full_url)
            if not listing_id:
                return None

            title_elem = item.css_first("a[data-marker='item-title']")
            if not title_elem:
                title_elem = link_elem
            title = title_elem.text(strip=True) if title_elem else ""
            if not title:
                title_meta = item.css_first("meta[itemprop='name']")
                if title_meta:
                    title = title_meta.attributes.get("content", "")
            if not title:
                return None

            price_elem = item.css_first("[data-marker='item-price'], meta[itemprop='price']")
            price = None
            if price_elem:
                price_meta = price_elem.attributes.get("content")
                if price_meta:
                    try:
                        price = int(price_meta)
                    except (ValueError, TypeError):
                        pass
                if not price:
                    price_text = price_elem.text(strip=True)
                    price = self._parse_price(price_text)

            location_elem = item.css_first("[data-marker='item-address'], [data-marker='item-location'], div.geo-root-BBVai")
            location = ""
            if location_elem:
                location = location_elem.text(strip=True)
                location = location.replace("📍", "").strip()

            date_elem = item.css_first("[data-marker='item-date']")
            published_at = self._parse_date(date_elem.text(strip=True) if date_elem else "")

            additional_params = self._extract_additional_params(item)

            category = self.config.category or "telefony"
            region = self.config.region or "sankt-peterburg"

            return Listing(
                id=listing_id,
                title=title,
                price=price,
                url=full_url,
                published_at=published_at,
                location=location,
                category=category,
                region=region,
                additional_params=additional_params
            )
        except Exception as e:
            logger.debug(f"Error parsing listing item: {e}")
            return None

    def _extract_id_from_url(self, url: str) -> Optional[str]:
        patterns = [
            r'/(\d+)$',
            r'/(\d+)\?',
            r'_(\d+)$',
            r'_(\d+)\?',
            r'/(\d+)/',
        ]
        for pattern in patterns:
            match = re.search(pattern, url)
            if match:
                return match.group(1)
        return None

    def _parse_price(self, price_text: str) -> Optional[int]:
        if not price_text:
            return None
        price_text = price_text.replace(" ", "").replace("\u2009", "").replace("\xa0", "").replace("₽", "").replace("Р", "").replace("руб", "").replace("руб.", "")
        match = re.search(r'(\d+)', price_text)
        if match:
            try:
                return int(match.group(1))
            except ValueError:
                return None
        return None

    def _parse_date(self, date_text: str) -> datetime:
        now = datetime.now()
        if not date_text:
            return now

        date_text = date_text.lower().strip()

        # Handle relative time: "X час(ов/а) назад", "X минут(ы/у) назад", "X день/дня/дней назад"
        hour_ago_match = re.search(r'(\d+)\s+(час|часа|часов)\s+назад', date_text)
        if hour_ago_match:
            hours = int(hour_ago_match.group(1))
            return now - timedelta(hours=hours)

        minute_ago_match = re.search(r'(\d+)\s+(минут|минуты|минуту)\s+назад', date_text)
        if minute_ago_match:
            minutes = int(minute_ago_match.group(1))
            return now - timedelta(minutes=minutes)

        day_ago_match = re.search(r'(\d+)\s+(день|дня|дней)\s+назад', date_text)
        if day_ago_match:
            days = int(day_ago_match.group(1))
            return now - timedelta(days=days)

        if "сегодня" in date_text or "today" in date_text:
            time_match = re.search(r'(\d{1,2}):(\d{2})', date_text)
            if time_match:
                hour, minute = int(time_match.group(1)), int(time_match.group(2))
                return now.replace(hour=hour, minute=minute, second=0, microsecond=0)
            return now.replace(hour=0, minute=0, second=0, microsecond=0)

        if "вчера" in date_text or "yesterday" in date_text:
            yesterday = now - timedelta(days=1)
            time_match = re.search(r'(\d{1,2}):(\d{2})', date_text)
            if time_match:
                hour, minute = int(time_match.group(1)), int(time_match.group(2))
                return yesterday.replace(hour=hour, minute=minute, second=0, microsecond=0)
            return yesterday.replace(hour=0, minute=0, second=0, microsecond=0)

        day_match = re.search(r'(\d{1,2})\s+(января|февраля|марта|апреля|мая|июня|июля|августа|сентября|октября|ноября|декабря)', date_text)
        if day_match:
            day = int(day_match.group(1))
            month_map = {
                "января": 1, "февраля": 2, "марта": 3, "апреля": 4,
                "мая": 5, "июня": 6, "июля": 7, "августа": 8,
                "сентября": 9, "октября": 10, "ноября": 11, "декабря": 12
            }
            month = month_map.get(day_match.group(2), now.month)
            year = now.year
            if month > now.month or (month == now.month and day > now.day):
                year -= 1
            return datetime(year, month, day)

        return now

    def _extract_additional_params(self, item) -> Dict[str, Any]:
        params = {}
        try:
            desc_elem = item.css_first("[data-marker='item-description']")
            if desc_elem:
                params["description"] = desc_elem.text(strip=True)[:500]

            metro_elem = item.css_first("[data-marker='item-metro']")
            if metro_elem:
                params["metro"] = metro_elem.text(strip=True)

            params_elem = item.css_first("[data-marker='item-params']")
            if params_elem:
                params_text = params_elem.text(strip=True)
                params["params_text"] = params_text
        except Exception:
            pass
        return params

    def get_catalog_url(self, page: int = 1) -> str:
        if self.config.monitor_url:
            base_url = self.config.monitor_url.split("?")[0]
            if page > 1:
                return f"{base_url}?p={page}"
            return base_url
        
        category_path = self.config.category or "telefony"
        region_path = self.config.region or "sankt-peterburg"
        url = f"{self.base_url}/{region_path}/{category_path}"
        if page > 1:
            url += f"?p={page}"
        return url

    def parse_total_pages(self, html: str) -> Optional[int]:
        try:
            tree = HTMLParser(html)
            pagination = tree.css("[data-marker='pagination-button']")
            max_page = 1
            for page_elem in pagination:
                try:
                    page_text = page_elem.text(strip=True)
                    if page_text.isdigit():
                        max_page = max(max_page, int(page_text))
                except Exception:
                    continue
            return max_page if max_page > 1 else None
        except Exception as e:
            logger.debug(f"Error parsing pagination: {e}")
            return None

