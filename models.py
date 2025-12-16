from datetime import datetime
from typing import Optional, Dict, Any, List
from pydantic import BaseModel, Field, HttpUrl


class Listing(BaseModel):
    id: str
    title: str
    price: Optional[int] = None
    url: HttpUrl
    published_at: datetime
    location: str
    category: str
    region: str
    additional_params: Dict[str, Any] = Field(default_factory=dict)
    created_at: datetime = Field(default_factory=datetime.now)
    updated_at: datetime = Field(default_factory=datetime.now)

    class Config:
        json_encoders = {
            datetime: lambda v: v.isoformat(),
            HttpUrl: str
        }


class Config(BaseModel):
    monitor_url: Optional[str] = None
    category: Optional[str] = None
    region: Optional[str] = None
    base_url: str = "https://www.avito.ru"
    request_delay: float = 0.1
    max_retries: int = 3
    retry_delay: float = 2.0
    timeout: int = 15
    user_agent: str = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
    db_path: str = "avito_parser.db"
    page_size: int = 50
    max_pages: Optional[int] = None
    telegram_bot_token: Optional[str] = None
    telegram_chat_ids: List[str] = Field(default_factory=list)
    check_interval: float = 6.0
    use_browser: bool = True

