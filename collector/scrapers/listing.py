"""Parse linked vacancy cards without relying on a single wrapper tag."""
import re
from datetime import datetime, timezone
from urllib.parse import urljoin, urlsplit
from zoneinfo import ZoneInfo
from lxml import html
from .base import BaseScraper, JobData

PATTERNS = {
    'dou_ua': r'/companies/[^/]+/vacancies/(\d+)/?$',
    'work_ua': r'/jobs/(\d+)/?$',
    'djinni': r'/jobs/(\d+)(?:-[^/]*)?/?$',
    'robota_ua': r'/vacancy/?(\d+)/?$',
    'grc_ua': r'/(?:vacancy|vacancies|job|jobdescription)/([\w-]+(?:/[\w-]+)?)/?$',
}
def text(node):
    return ' '.join(' '.join(node.itertext()).split())

def pick(card, xpath):
    nodes = card.xpath(xpath)
    return text(nodes[0]) if nodes else ''

def parse_cards(body, base, source, limit):
    root = html.fromstring(body)
    results = {}
    for a in root.xpath('//a[@href]'):
        url = urlsplit(urljoin(base, a.get('href')))
        match = re.search(PATTERNS[source], url.path)
        if not match or url.scheme != 'https' or url.hostname != urlsplit(base).hostname:
            continue
        ident = match[1]
        title = pick(a, './/h2|.//h3|.//h4') or text(a)
        if source=='grc_ua' and (not title or title.casefold() in ('деталі','детальніше')):
            for parent in list(a.iterancestors())[:4]:
                names=parent.xpath('.//h2|.//h3|.//h4')
                if len(names)==1:
                    title=text(names[0])
                    break
        if len(title)<3 or title.casefold() in ('деталі','детальніше','відгукнутися'):
            continue
        if ident in results:
            continue
        card = next((p for p in a.iterancestors() if p.tag in ('li','article') or
                     set((p.get('class') or '').split()) & {'card','job-item','l-vacancy','job-list-item','job-link','vacancy-card'}), a.getparent())
        if card is None:
            continue
        company = pick(card,'.//*[contains(@class,"company") or contains(@class,"text-gray-800")]')
        if not company:
            company = next(iter(card.xpath('.//img[contains(@class,"logo")]/@alt')),'')
        date = None
        for attr in card.xpath('.//time/@datetime|.//*[@itemprop="datePosted"]/@content|.//*[@title]/@title|.//*[contains(@class,"date")]/text()|.//time/text()'):
            try:
                if re.fullmatch(r'\d{1,2}:\d\d \d\d\.\d\d\.\d{4}',attr.strip()):
                    dt = datetime.strptime(attr.strip(),'%H:%M %d.%m.%Y').replace(tzinfo=ZoneInfo('Europe/Kyiv'))
                    date = dt.astimezone(timezone.utc).replace(tzinfo=None)
                else:
                    date = BaseScraper._parse_uk_date(attr)
            except ValueError:
                continue
            if date:
                break
        if not date:
            for value in card.xpath('.//span[not(*)]/text()'):
                if re.fullmatch(r'\s*(?:сьогодні|вчора|\d+\s+(?:хв\w*|год\w*|дн\w*)\s+тому)\s*',value,re.I):
                    date=BaseScraper._parse_uk_date(value)
                    if date: break
        salary = pick(card,'.//*[contains(@class,"salary")]')
        if not salary:
            m=re.search(r'\d[\d\s]*(?:[–—-]\s*\d[\d\s]*)?\s*грн',text(card))
            salary=m.group().strip() if m else ''
        location=pick(card,'.//*[contains(@class,"cities") or contains(@class,"location")]')
        desc=pick(card,'.//p|.//*[contains(@class,"description") or contains(@class,"sh-info")]')
        results[ident] = JobData(external_id=('dou_' if source=='dou_ua' else 'grc_' if source=='grc_ua' else '')+ident,
            source=source,title=title,url=url._replace(query='',fragment='').geturl(),
            company=company,description=desc[:600],salary=salary,location=location,
            published_at=date,is_remote=source!='grc_ua' or BaseScraper._detect_remote(text(card)))
        if len(results)>=limit:
            break
    return list(results.values())
