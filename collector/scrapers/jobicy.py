"""
scrapers/jobicy.py — Jobicy.com, публічний REST API (безкоштовний, без ключа)
Документація: https://jobicy.com/api/jobs

Це джерело — глобальні remote-вакансії, і сайт, і самі вакансії повністю
англомовні. Тому воно НЕ бере участі у звичайному розподілі по категоріях
(python/js/devops/design/qa/marketing) — щоб не змішувати англомовні
вакансії з основним потоком. Скрапиться окремо, лише під фільтр "english"
(див. scrapers/__init__.py :: ENGLISH_SCRAPERS, fetch_english_jobs).
"""
import json
from urllib.parse import urlencode
from upstream import get
import logging
from datetime import datetime
from typing import List, Optional
from .base import BaseScraper, JobData

logger = logging.getLogger(__name__)

API_URL = "https://jobicy.com/api/jobs"

# Jobicy повертає "400 Bad Request" на дефолтний User-Agent httpx
# (python-httpx/x.x) — так само, як RemoteOK віддавав 403 (див. remoteok.py).
# Із "браузерним" UA API відповідає нормально.
HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                  "(KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36",
    "Accept": "application/json",
}

# Jobicy фільтрує через query-параметр "tag" (вузька технологія) або
# "industry" (широка галузь). Без жодного з них API повертає всі вакансії.
# Джерело англомовне (див. scrapers/__init__.py :: ENGLISH_SCRAPERS), тому
# з бота воно завжди запитується з category="english" — без фільтра тегом,
# щоб віддати максимально широкий потік вакансій під цей єдиний фільтр.
KEYWORD_PARAMS = {
    "remote":    {},
    "python":    {"tag": "python"},
    "js":        {"tag": "javascript"},
    "java":      {"tag": "java"},
    "devops":    {"tag": "devops"},
    "design":    {"industry": "design"},
    "qa":        {"tag": "qa"},
    "marketing": {"industry": "marketing"},
    "english":   {},
    "all":       {},
}


class JobicyScraper(BaseScraper):
    source_name = "jobicy"
    source_label = "Jobicy.com"

    def fetch_jobs(self, category: str = "remote", max_count: int = 50) -> List[JobData]:
        params = dict(KEYWORD_PARAMS.get(category, {}))
        params["count"] = min(max_count, 50)  # API обмежує count

        try:
            data=json.loads(get(API_URL+"?"+urlencode(params)))
        except Exception as e:
            raise ValueError(f"Jobicy недоступна: {e}")

        raw_jobs = data.get("jobs", [])
        self.logger.info(f"Отримано з API: {len(raw_jobs)} вакансій")

        jobs = []
        for item in raw_jobs[:max_count]:
            try:
                job = self._parse_item(item)
                if job:
                    jobs.append(job)
            except Exception as e:
                self.logger.debug(f"Пропуск запису: {e}")

        return jobs

    def _parse_item(self, item: dict) -> Optional[JobData]:
        external_id = str(item.get("id") or "")
        url = item.get("url") or ""
        title = self._clean_text(item.get("jobTitle") or "")
        if not external_id or not url or not title:
            return None

        company = self._clean_text(item.get("companyName") or "") or None
        location = self._clean_text(item.get("jobGeo") or "") or None

        # jobLevel ("Senior Level", "Entry Level", "Mid Level"...) додаємо в
        # опис — існуюча логіка detect_experience() в enricher.py вже вміє
        # розпізнавати ці ключові слова, окремий код тут не потрібен.
        job_level = self._clean_text(item.get("jobLevel") or "")
        excerpt = self._clean_text(item.get("jobExcerpt") or item.get("jobDescription") or "")
        description_parts = [p for p in (job_level, excerpt) if p]
        description = " | ".join(description_parts)[:600] or None

        salary = self._format_salary(item)

        published_at = self._parse_pub_date(item.get("pubDate"))

        return JobData(
            external_id=external_id,
            source="jobicy",
            title=title,
            url=url,
            company=company,
            location=location,
            salary=salary,
            description=description,
            category="remote",
            is_remote=True,
            published_at=published_at,
        )

    @staticmethod
    def _format_salary(item: dict) -> Optional[str]:
        """
        Jobicy дає РІЧНУ зарплату (annualSalaryMin/Max) в USD, а вся решта
        системи (enricher.py, фільтр salary_min у підписці) рахує зарплату
        як МІСЯЧНУ. Якщо просто підставити річні цифри як текст, регулярка
        _USD_RANGE у enricher.py або підхопить їх як місячні (завищивши
        зарплату у ~12 разів), або відкине як "неправдоподібні" — і в
        обох випадках зламає фільтр по зарплаті для всіх джерел одразу.
        Тому переводимо річну зарплату в місячну ще на етапі парсингу.
        """
        period = (item.get("salaryPeriod") or "yearly").lower()
        lo = item.get("salaryMin") or item.get("annualSalaryMin")
        hi = item.get("salaryMax") or item.get("annualSalaryMax")
        currency = (item.get("salaryCurrency") or "USD").upper()
        if currency != "USD" or not (lo or hi):
            return None
        if period not in {"annual", "yearly", "monthly"}:
            return None
        if period == "monthly":
            return f"${lo} - ${hi} / міс" if lo and hi else f"${lo or hi} / міс"
        if lo and hi:
            return f"${round(lo / 12)} - ${round(hi / 12)} / міс (з річної ${lo}-${hi})"
        val = lo or hi
        return f"${round(val / 12)} / міс (з річної ${val})"

    @staticmethod
    def _parse_pub_date(raw: str) -> Optional[datetime]:
        if not raw:
            return None
        from availability import utc
        iso = utc(raw)
        if iso:
            return iso
        for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%dT%H:%M:%S", "%Y-%m-%d"):
            try:
                return datetime.strptime(raw, fmt)
            except ValueError:
                continue
        return None
