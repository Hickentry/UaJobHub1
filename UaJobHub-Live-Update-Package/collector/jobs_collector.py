"""Convert the shared verified collection to the website schema."""

import hashlib
import logging
import os
import random
import re
import time
from datetime import datetime
from typing import Callable, Dict, List, Optional, Sequence, Tuple
from urllib.parse import urlparse

from scrapers.base import JobData

logger = logging.getLogger(__name__)

MAX_JOBS = int(os.getenv("JOBS_MAX_TOTAL", "800"))             # стеля для всього сайту

SOURCE_LABELS = {
    "remoteok": "Remote OK", "jobicy": "Jobicy", "weworkremotely": "We Work Remotely", "grc_ua": "GRC.ua",
    "djinni":    "Djinni",
    "work_ua":   "Work.ua",
    "dou_ua":    "DOU",
    "robota_ua": "Robota.ua",
}

REMOTE_LABEL = "Віддалено"

# Канонічна назва міста — перша. Решта — варіанти написання в оголошеннях.
_CITY_GROUPS = [
    ["Київ", "kyiv", "kiev", "киев"],
    ["Львів", "lviv", "львов"],
    ["Харків", "kharkiv", "kharkov", "харьков"],
    ["Одеса", "odesa", "odessa", "одесса"],
    ["Дніпро", "dnipro", "днепр", "dnipropetrovsk"],
    ["Запоріжжя", "zaporizhzhia", "zaporizhia", "запорожье"],
    ["Вінниця", "vinnytsia", "винница"],
    ["Івано-Франківськ", "ivano-frankivsk"],
    ["Тернопіль", "ternopil"],
    ["Чернівці", "chernivtsi"],
    ["Полтава", "poltava"],
    ["Черкаси", "cherkasy"],
    ["Суми", "sumy"],
    ["Хмельницький", "khmelnytskyi"],
    ["Житомир", "zhytomyr"],
    ["Рівне", "rivne"],
    ["Луцьк", "lutsk"],
    ["Ужгород", "uzhhorod"],
    ["Миколаїв", "mykolaiv"],
    ["Кропивницький", "kropyvnytskyi"],
    ["Чернігів", "chernihiv"],
]

_REMOTE_RE = re.compile(r"віддал|дистанц|remote|удален|вдома", re.IGNORECASE)

_DESIGN_RE = re.compile(r"design|дизайн|\bux\b|\bui\b|figma|illustrat|графічн|motion", re.IGNORECASE)
_MARKETING_RE = re.compile(
    r"marketing|маркетинг|маркетол|\bsmm\b|\bseo\b|\bppc\b|таргет|копірайт|copywrit|контент|\bpr\b|реклам",
    re.IGNORECASE,
)
_SALES_RE = re.compile(
    r"sales|продаж|account manager|business development|\bbdm\b|lead generation|торгов",
    re.IGNORECASE,
)
_IT_RE = re.compile(
    r"develop|engineer|програм|розробник|devops|\bqa\b|\bsdet\b|тестувальн|python|java|react|node|"
    r"front[- ]?end|back[- ]?end|full[- ]?stack|data |software|android|\bios\b|\.net|c\+\+|\bphp\b|"
    r"golang|\bsre\b|sysadmin|сисадмін|системн|аналітик|product manager|project manager|scrum|"
    r"\bit\b|\bаі\b|\bai\b|machine learning|cyber|security|безпек",
    re.IGNORECASE,
)

# Категорія запиту → категорія сайту (коли запит вузький і однозначний)
_SCRAPE_CATEGORY_TO_SITE = {
    "python": "IT", "js": "IT", "java": "IT", "devops": "IT", "qa": "IT", "it": "IT",
    "design": "Дизайн",
    "marketing": "Маркетинг",
}


def _clip(text: Optional[str], limit: int) -> str:
    text = re.sub(r"\s+", " ", text or "").strip()
    return text if len(text) <= limit else text[: limit - 1].rstrip() + "…"


def extract_cities(location_text: str, is_remote: bool) -> List[str]:
    """Список міст для фільтра: канонічні назви + 'Віддалено', якщо вакансія remote."""
    text = (location_text or "").lower()
    cities: List[str] = []
    for group in _CITY_GROUPS:
        if any(variant.lower() in text for variant in group):
            cities.append(group[0])
    if is_remote or _REMOTE_RE.search(location_text or ""):
        cities.append(REMOTE_LABEL)
    return cities


def infer_category(title: str, scrape_category: str) -> str:
    specific = _SCRAPE_CATEGORY_TO_SITE.get(scrape_category)
    if specific:
        return specific
    if _DESIGN_RE.search(title):
        return "Дизайн"
    if _MARKETING_RE.search(title):
        return "Маркетинг"
    if _SALES_RE.search(title):
        return "Продажі"
    if _IT_RE.search(title):
        return "IT"
    return "Інше"


def _is_http_url(url: str) -> bool:
    try:
        return urlparse(url).scheme in ("http", "https")
    except ValueError:
        return False


def to_site_job(job: JobData, scrape_category: str) -> Optional[Dict]:
    """JobData → словник у форматі, який очікує фронтенд (див. uajobhub.html)."""
    if not job.title or not job.url or not _is_http_url(job.url):
        return None

    cities = extract_cities(job.location or "", job.is_remote)
    if cities:
        location = ", ".join(cities)
    else:
        location = _clip(job.location, 60) or "Україна"
        cities = [location]

    return {
        "id": hashlib.sha1(job.url.encode("utf-8")).hexdigest()[:12],
        "title": _clip(job.title, 140),
        "company": _clip(job.company, 80) or "Компанія не вказана",
        "salary": _clip(job.salary, 60) or None,
        "location": location,
        "cities": cities,
        "category": infer_category(job.title, scrape_category),
        "source": SOURCE_LABELS.get(job.source, job.source),
        "url": job.url,
        "checkedAt": job.checked_at.isoformat() + "Z" if job.checked_at else None,
        "publishedAt": job.published_at.replace(microsecond=0).isoformat() + "Z" if job.published_at else None,
    }


def collect_jobs():
    from source_cycle import snapshot
    raw, health = snapshot()
    items = [to_site_job(job, "remote") for job in raw]
    return dedupe_and_sort([item for item in items if item]), health


def dedupe_and_sort(jobs: List[Dict]) -> List[Dict]:
    """Прибирає дублі між сайтами, сортує (найновіші зверху) і обрізає до MAX_JOBS."""
    seen_urls = set()
    unique = []
    for item in jobs:
        if item["url"] in seen_urls:
            continue
        seen_urls.add(item["url"])
        unique.append(item)
    unique.sort(key=lambda j: j.get("publishedAt") or "", reverse=True)
    return unique[:MAX_JOBS]
