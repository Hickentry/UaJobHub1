from upstream import get
from .base import BaseScraper
from .listing import parse_cards

class RenderedListing(BaseScraper):
    def fetch_jobs(self, category='remote', max_count=40):
        rows = parse_cards(get(self.url).decode("utf-8","replace"),self.url,self.source_name,max_count)
        if rows:
            return rows
        from playwright.sync_api import sync_playwright, TimeoutError as PageTimeout
        with sync_playwright() as engine:
            browser = engine.chromium.launch()
            try:
                page = browser.new_page(locale='uk-UA')
                response = page.goto(self.url,wait_until='domcontentloaded',timeout=20000)
                if not response or not response.ok:
                    raise RuntimeError('Недоступна сторінка пошуку')
                try:
                    page.locator('a[href*="/vacancy"],a[href*="/vacancies/"],a[href*="/job/"],a[href*="/jobdescription/"]').first.wait_for(state='attached',timeout=12000)
                except PageTimeout:
                    pass
                return parse_cards(page.content(),self.url,self.source_name,max_count)
            finally:
                browser.close()
