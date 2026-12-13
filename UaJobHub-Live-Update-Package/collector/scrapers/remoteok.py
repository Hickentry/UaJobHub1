"""
scrapers/remoteok.py — RemoteOK.com, публічний JSON API (безкоштовний, без ключа)
Документація: https://remoteok.com/api

Один з найвідоміших міжнародних бордів remote-вакансій. Сайт і всі вакансії
повністю англомовні, тому джерело НЕ бере участі у звичайному розподілі по
категоріях (python/js/devops/design/qa/marketing) — щоб не змішувати їх з
основним потоком. Скрапиться окремо, лише під фільтр "english" (див.
scrapers/__init__.py :: ENGLISH_SCRAPERS, fetch_english_jobs).

API повертає єдиний JSON-масив без фільтрації за категорією на рівні
запиту — перший елемент масиву є не вакансією, а легальним дисклеймером
(`{"legal": "..."}`), тому його завжди пропускаємо.
"""
import json
from urllib.parse import urlencode
from upstream import get
import logging
from datetime import datetime
from typing import List, Optional
from .base import BaseScraper, JobData

logger = logging.getLogger(__name__)

API_URL = "https://remoteok.com/api"

HEADERS = {
    # RemoteOK віддає 403 без "схожого на браузер" User-Agent.
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                  "(KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36",
    "Accept": "application/json",
}

# Локальна фільтрація по тегам вакансії (поле "tags" в кожному записі API).
# У боті це джерело завжди запитується з category="english" (без фільтра
# тегом) — щоб віддати максимально широкий потік під єдиний фільтр.
CATEGORY_TAGS = {
    "remote":    None,
    "english":   None,
    "python":    {"python", "django", "flask"},
    "js":        {"javascript", "js", "react", "vue", "angular", "node", "frontend", "front-end"},
    "java":      {"java", "kotlin", "spring"},
    "devops":    {"devops", "docker", "kubernetes", "aws", "sre", "infrastructure", "cloud"},
    "design":    {"design", "ui", "ux", "figma"},
    "qa":        {"qa", "test", "testing", "quality assurance", "sdet"},
    "marketing": {"marketing", "seo", "content", "growth", "social media"},
    "all":       None,
}


class RemoteOkScraper(BaseScraper):
    source_name = "remoteok"
    source_label = "RemoteOK.com"

    def fetch_jobs(self, category: str = "remote", max_count: int = 50) -> List[JobData]:
        try:
            data=json.loads(get(API_URL))
        except Exception as e:
            raise ValueError(f"RemoteOK недоступна: {e}")

        if not isinstance(data, list):
            raise ValueError("RemoteOK: неочікуваний формат відповіді")

        # Перший елемент — дисклеймер {"legal": "..."}, не вакансія.
        raw_jobs = [item for item in data if isinstance(item, dict) and item.get("id")]
        self.logger.info(f"Отримано з API: {len(raw_jobs)} вакансій")

        wanted_tags = CATEGORY_TAGS.get(category)

        jobs = []
        for item in raw_jobs:
            try:
                job = self._parse_item(item, wanted_tags)
                if job:
                    jobs.append(job)
                if len(jobs) >= max_count:
                    break
            except Exception as e:
                self.logger.debug(f"Пропуск запису: {e}")

        return jobs

    def _parse_item(self, item: dict, wanted_tags: Optional[set]) -> Optional[JobData]:
        tags = [str(t).lower() for t in (item.get("tags") or [])]

        if wanted_tags and not (wanted_tags & set(tags)):
            return None

        external_id = str(item.get("id") or "")
        url = item.get("url") or (f"https://remoteok.com/l/{external_id}" if external_id else "")
        title = self._clean_text(item.get("position") or item.get("title") or "")
        if not external_id or not url or not title:
            return None

        company = self._clean_text(item.get("company") or "") or None
        location = self._clean_text(item.get("location") or "") or "Remote"

        description = self._clean_text(item.get("description") or "")[:600] or None

        salary = self._format_salary(item)
        published_at = self._parse_date(item.get("date"))

        return JobData(
            external_id=external_id,
            source="remoteok",
            title=title,
            url=url,
            company=company,
            location=location,
            salary=salary,
            description=description,
            category="remote",
            is_remote=True,
            published_at=published_at,
            tags=tags[:8],
        )

    @staticmethod
    def _format_salary(item: dict) -> Optional[str]:
        """
        RemoteOK дає РІЧНУ зарплату (salary_min/salary_max) в USD, а решта
        системи рахує зарплату як МІСЯЧНУ (той самий підхід, що й у
        scrapers/jobicy.py) — переводимо в місячну ще при парсингу.
        """
        lo = item.get("salary_min")
        hi = item.get("salary_max")
        if not (lo or hi):
            return None
        try:
            if lo and hi:
                return f"${round(int(lo) / 12)} - ${round(int(hi) / 12)} / міс (з річної ${lo}-${hi})"
            val = int(lo or hi)
            return f"${round(val / 12)} / міс (з річної ${val})"
        except (TypeError, ValueError):
            return None

    @staticmethod
    def _parse_date(raw: str) -> Optional[datetime]:
        if not raw:
            return None
        # RemoteOK формат: "2026-06-30T12:00:00+00:00"
        for fmt in ("%Y-%m-%dT%H:%M:%S%z", "%Y-%m-%dT%H:%M:%S"):
            try:
                dt = datetime.strptime(raw, fmt)
                from availability import utc
                return utc(dt)
            except ValueError:
                continue
        return None
