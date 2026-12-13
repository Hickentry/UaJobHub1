from upstream import get
from .base import BaseScraper
from .listing import parse_cards

BASE = "https://www.work.ua/jobs-remote/"
CATEGORY_MAP = {
    "remote":    "https://www.work.ua/jobs-remote/",
    "it":        "https://www.work.ua/jobs-remote+it/",
    "design":    "https://www.work.ua/jobs-remote+design/",
    "marketing": "https://www.work.ua/jobs-remote+marketing/",
    "python":    "https://www.work.ua/jobs-remote/?q=python",
    "js":        "https://www.work.ua/jobs-remote/?q=javascript",
    "java":      "https://www.work.ua/jobs-remote/?q=java",
    "devops":    "https://www.work.ua/jobs-remote/?q=devops",
    "qa":        "https://www.work.ua/jobs-remote/?q=qa",
    "all":       "https://www.work.ua/jobs-remote/",
}

class WorkUaScraper(BaseScraper):
    source_name = "work_ua"
    source_label = "Work.ua"

    def fetch_jobs(self, category="remote", max_count=50):
        url = CATEGORY_MAP.get(category, CATEGORY_MAP["remote"])
        return parse_cards(get(url).decode("utf-8","replace"),url,self.source_name,max_count)
