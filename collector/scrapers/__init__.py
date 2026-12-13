"""
scrapers/__init__.py
Агрегатор всіх парсерів
"""

import logging
from typing import List
from .base import JobData
from .djinni import DjinniScraper
from .work_ua import WorkUaScraper
from .robota_ua import RobotaUaScraper
from .dou_ua import DouUaScraper
from .jobicy import JobicyScraper
from .grc_ua import GrcUaScraper
from .remoteok import RemoteOkScraper
from .weworkremotely import WeWorkRemotelyScraper

logger = logging.getLogger(__name__)

ALL_SCRAPERS = [
    DjinniScraper,
    WorkUaScraper,
    RobotaUaScraper,
    DouUaScraper,
    GrcUaScraper,
]

# Виключно англомовні сайти (і UI, і самі вакансії) не беруть участі у
# звичайному розподілі по категоріях (python/js/devops/design/qa/marketing/
# /remote), щоб не змішувати їх з основним потоком. Всі їхні вакансії
# збираються ОКРЕМО, під єдину категорію "english" (див. fetch_english_jobs).
ENGLISH_SCRAPERS = [
    WeWorkRemotelyScraper,
    RemoteOkScraper,
    JobicyScraper,
]


def fetch_all_jobs(category: str = "remote", max_per_source: int = 50) -> List[JobData]:
    """
    Запустити всі парсери (крім англомовних, див. fetch_english_jobs) і
    повернути об'єднаний список вакансій.
    Помилка одного джерела (напр. GRC.ua без встановленого Playwright, чи
    тимчасово недоступний Jobicy) не повинна валити весь /refresh — тому
    кожен парсер обгорнутий в safe_fetch(), який сам ловить винятки.
    """
    all_jobs: List[JobData] = []

    for ScraperClass in ALL_SCRAPERS:
        scraper = ScraperClass()
        jobs = scraper.safe_fetch(category=category, max_count=max_per_source)
        all_jobs.extend(jobs)
        logger.info(f"{scraper.source_label}: +{len(jobs)} вакансій")

    # Дедуплікація по URL
    seen_urls = set()
    unique_jobs = []
    for job in all_jobs:
        if job.url not in seen_urls:
            seen_urls.add(job.url)
            unique_jobs.append(job)

    logger.info(f"Всього унікальних вакансій: {len(unique_jobs)} (з {len(all_jobs)})")
    return unique_jobs


def fetch_english_jobs(max_per_source: int = 50) -> List[JobData]:
    """
    Окремий пул джерел, де ВСІ вакансії англомовні (наразі — WeWorkRemotely.com).
    Використовується виключно для категорії/фільтра "english", щоб ці
    вакансії ніколи не потрапляли у загальні категорії (remote/python/...).
    """
    all_jobs: List[JobData] = []

    for ScraperClass in ENGLISH_SCRAPERS:
        scraper = ScraperClass()
        jobs = scraper.safe_fetch(category="english", max_count=max_per_source)
        all_jobs.extend(jobs)
        logger.info(f"{scraper.source_label}: +{len(jobs)} вакансій")

    seen_urls = set()
    unique_jobs = []
    for job in all_jobs:
        if job.url not in seen_urls:
            seen_urls.add(job.url)
            unique_jobs.append(job)

    logger.info(f"Всього унікальних (english): {len(unique_jobs)} (з {len(all_jobs)})")
    return unique_jobs


__all__ = [
    "fetch_all_jobs", "fetch_english_jobs", "JobData",
    "DjinniScraper", "WorkUaScraper", "RobotaUaScraper",
    "DouUaScraper", "JobicyScraper", "GrcUaScraper",
    "RemoteOkScraper", "WeWorkRemotelyScraper",
]
