from upstream import get
from .base import BaseScraper
from .listing import parse_cards

BASE = "https://djinni.co/jobs/"
KEYWORD_MAP = {
    "remote":    "?employment=remote",
    "python":    "?primary_keyword=Python&employment=remote",
    "js":        "?primary_keyword=JavaScript&employment=remote",
    "java":      "?primary_keyword=Java&employment=remote",
    "devops":    "?primary_keyword=DevOps&employment=remote",
    "design":    "?primary_keyword=UX%2FUI+Design&employment=remote",
    "qa":        "?primary_keyword=QA+Manual&employment=remote",
    "marketing": "?primary_keyword=Marketing&employment=remote",
    "all":       "",
}

class DjinniScraper(BaseScraper):
    source_name = "djinni"
    source_label = "Djinni"

    def fetch_jobs(self, category="remote", max_count=50):
        url = BASE + KEYWORD_MAP.get(category, KEYWORD_MAP["remote"])
        return parse_cards(get(url).decode("utf-8","replace"),url,self.source_name,max_count)
