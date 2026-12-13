from upstream import get
from .base import BaseScraper
from .listing import parse_cards

BASE = "https://jobs.dou.ua/vacancies/"
CATEGORY_MAP = {
    "remote":    "https://jobs.dou.ua/vacancies/?remote",
    "python":    "https://jobs.dou.ua/vacancies/?category=Python&remote",
    "js":        "https://jobs.dou.ua/vacancies/?category=Front+End&remote",
    "java":      "https://jobs.dou.ua/vacancies/?category=Java&remote",
    "devops":    "https://jobs.dou.ua/vacancies/?category=DevOps&remote",
    "design":    "https://jobs.dou.ua/vacancies/?category=Design&remote",
    "qa":        "https://jobs.dou.ua/vacancies/?category=QA&remote",
    "marketing": "https://jobs.dou.ua/vacancies/?category=Marketing&remote",
    "all":       "https://jobs.dou.ua/vacancies/?remote",
}

class DouUaScraper(BaseScraper):
    source_name = "dou_ua"
    source_label = "DOU"

    def fetch_jobs(self, category="remote", max_count=50):
        url = CATEGORY_MAP.get(category, CATEGORY_MAP["remote"])
        from .rss import read_feed
        from xml.etree.ElementTree import ParseError
        try:
            rows = read_feed(get(url.replace("/vacancies/", "/vacancies/feeds/")),self.source_name,max_count)
            if rows:
                return rows
        except (OSError,ParseError) as exc:
            self.logger.info("RSS: %s",exc)
        return parse_cards(get(url).decode("utf-8","replace"),url,self.source_name,max_count)
