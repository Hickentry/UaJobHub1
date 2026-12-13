from upstream import get
from .rss import read_feed
from .base import BaseScraper

class WeWorkRemotelyScraper(BaseScraper):
    source_name = "weworkremotely"
    source_label = "We Work Remotely"
    def fetch_jobs(self, category="english", max_count=50):
        return read_feed(get("https://weworkremotely.com/remote-jobs.rss"),self.source_name,max_count)
