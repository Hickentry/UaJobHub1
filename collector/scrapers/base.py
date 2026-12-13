"""
scrapers/base.py
Базовий клас для всіх парсерів
"""

import hashlib
import logging
import re
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import List, Optional

logger = logging.getLogger(__name__)

_UA_MONTHS = {
    "січня": 1, "лютого": 2, "березня": 3, "квітня": 4, "травня": 5, "червня": 6,
    "липня": 7, "серпня": 8, "вересня": 9, "жовтня": 10, "листопада": 11, "грудня": 12,
    "січ": 1, "лют": 2, "бер": 3, "кві": 4, "тра": 5, "чер": 6,
    "лип": 7, "сер": 8, "вер": 9, "жов": 10, "лис": 11, "гру": 12,
}

# "X хв/хвилин тому", "X год/годин тому", "X дн/днів тому"
_UA_RELATIVE_RE = re.compile(
    r"(\d+)\s*(хв|хвилин[аиу]?|год|годин[аиу]?|дн(?:ів|і|я|ь)?|день)\s*тому",
    re.IGNORECASE,
)
# "сьогодні [о HH:MM]", "вчора [о HH:MM]"
_UA_TODAY_RE = re.compile(r"(сьогодні|вчора)(?:\s*о\s*(\d{1,2}):(\d{2}))?", re.IGNORECASE)
# "DD <місяць> [YYYY] [о HH:MM]", напр. "3 липня 2026" / "22 червня"
_UA_ABS_DATE_RE = re.compile(
    r"(\d{1,2})\s+([а-яіїєґ]+)\s*(\d{4})?(?:\s*(?:о|,)?\s*(\d{1,2}):(\d{2}))?",
    re.IGNORECASE,
)
# "DD.MM.YYYY [HH:MM]"
_NUMERIC_DATE_RE = re.compile(r"(\d{1,2})\.(\d{1,2})\.(\d{4})(?:\s+(\d{1,2}):(\d{2}))?")


@dataclass
class JobData:
    """Сирі дані вакансії від парсера"""
    external_id: str
    source: str
    title: str
    url: str
    company: Optional[str] = None
    location: Optional[str] = None
    salary: Optional[str] = None
    description: Optional[str] = None
    category: Optional[str] = None
    is_remote: bool = False
    published_at: Optional[datetime] = None
    checked_at: Optional[datetime] = None
    tags: List[str] = field(default_factory=list)

    def content_hash(self) -> str:
        """Хеш для дедуплікації — по URL"""
        return hashlib.sha256(self.url.encode()).hexdigest()[:64]


class BaseScraper(ABC):
    """Абстрактний базовий парсер"""

    source_name: str = "unknown"
    source_label: str = "Unknown"

    def __init__(self):
        self.logger = logging.getLogger(f"scrapers.{self.source_name}")

    @abstractmethod
    def fetch_jobs(self, category: str = "remote", max_count: int = 50) -> List[JobData]:
        """
        Отримати вакансії з джерела.
        Повертає список JobData.
        """
        pass

    def safe_fetch(self, category: str = "remote", max_count: int = 50) -> List[JobData]:
        """Обгортка з обробкою помилок"""
        try:
            self.logger.info(f"Починаємо збір з {self.source_label}...")
            jobs = self.fetch_jobs(category=category, max_count=max_count)
            self.logger.info(f"{self.source_label}: знайдено {len(jobs)} вакансій")
            return jobs
        except Exception as e:
            self.logger.error(f"{self.source_label}: помилка парсингу — {e}", exc_info=True)
            return []

    @staticmethod
    def _clean_text(text: str) -> str:
        """Очистка зайвих пробілів і HTML"""
        if not text:
            return ""
        import re
        text = re.sub(r"<[^>]+>", " ", text)      # прибираємо HTML-теги
        text = re.sub(r"\s+", " ", text)            # нормалізуємо пробіли
        return text.strip()

    @staticmethod
    def _parse_uk_date(text: str) -> Optional[datetime]:
        """
        Витягує реальну дату публікації з довільного українського тексту
        картки (work.ua/robota.ua/grc.ua/dou.ua зазвичай не мають окремого
        machine-readable атрибута дати, тільки текст на кшталт "сьогодні",
        "3 год тому", "22 червня").

        Повертає None, якщо в тексті не знайдено розпізнаваного патерну —
        виклик-код тоді лишає published_at=None і покладається на created_at
        (час парсингу) як fallback, а НЕ вважає вакансію штучно новою/старою.
        """
        if not text:
            return None
        text = text.strip().lower()
        # Дата завжди коротка ("сьогодні о 14:32", "22 червня"). Довгий текст
        # — це, найімовірніше, агрегований блок (опис вакансії тощо), що
        # обходиться раніше за конкретний елемент з датою при DFS-обході
        # вкладених <div>. Обрізаємо, щоб не хапати випадковий збіг деінде.
        if len(text) > 60:
            return None
        from availability import utc
        from zoneinfo import ZoneInfo
        zone = ZoneInfo("Europe/Kyiv")
        iso = utc(text.upper())
        if iso:
            return iso if re.search(r"(?:z|[+-]\d{2}:?\d{2})$",text) else utc(iso.replace(tzinfo=zone))
        now = datetime.now(zone).replace(tzinfo=None)

        m = _UA_RELATIVE_RE.search(text)
        if m:
            amount = int(m.group(1))
            unit = m.group(2)
            if unit.startswith("хв"):
                return datetime.utcnow() - timedelta(minutes=amount)
            if unit.startswith("год"):
                return datetime.utcnow() - timedelta(hours=amount)
            if unit.startswith(("дн", "день")):
                return datetime.utcnow() - timedelta(days=amount)

        m = _UA_TODAY_RE.search(text)
        if m:
            base_day = now if m.group(1) == "сьогодні" else now - timedelta(days=1)
            if m.group(2) and m.group(3):
                return utc(base_day.replace(tzinfo=zone, hour=int(m.group(2)), minute=int(m.group(3)),
                                         second=0, microsecond=0))
            return utc(base_day.replace(tzinfo=zone,hour=0,minute=0,second=0,microsecond=0))

        m = _NUMERIC_DATE_RE.search(text)
        if m:
            day, month, year = int(m.group(1)), int(m.group(2)), int(m.group(3))
            hour = int(m.group(4)) if m.group(4) else 0
            minute = int(m.group(5)) if m.group(5) else 0
            try:
                return utc(datetime(year, month, day, hour, minute,tzinfo=zone))
            except ValueError:
                return None

        m = _UA_ABS_DATE_RE.search(text)
        if m:
            day = int(m.group(1))
            month = _UA_MONTHS.get(m.group(2))
            if not month:
                return None
            year = int(m.group(3)) if m.group(3) else now.year
            hour = int(m.group(4)) if m.group(4) else 0
            minute = int(m.group(5)) if m.group(5) else 0
            try:
                candidate = datetime(year, month, day, hour, minute)
            except ValueError:
                return None
            # Якщо рік не вказано і дата вийшла в майбутньому (напр. зараз
            # січень, а картка каже "30 грудня" без року) — це минулий рік.
            if not m.group(3) and candidate > now:
                candidate = candidate.replace(year=year - 1)
            return utc(candidate.replace(tzinfo=zone))

        return None

    @staticmethod
    def _detect_remote(text: str) -> bool:
        """Перевірка чи вакансія дистанційна"""
        remote_keywords = [
            "remote", "дистанційно", "дистанційна", "віддалено",
            "удалённо", "удалённая", "работа из дома", "робота вдома",
            "home office", "work from home", "wfh"
        ]
        text_lower = text.lower()
        return any(kw in text_lower for kw in remote_keywords)
