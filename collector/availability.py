"""Check the identity, publication date and availability of an original listing."""
from datetime import datetime, timedelta, timezone
from html.parser import HTMLParser
import json
import logging
from contextlib import contextmanager, ExitStack
from threading import local
import re
from urllib.parse import urlsplit
from urllib.request import Request, build_opener, HTTPRedirectHandler
from urllib.error import URLError, HTTPError
from upstream import check, backoff

WINDOW = timedelta(hours=24)
HOSTS = {
    'work_ua': 'work.ua', 'dou_ua': 'jobs.dou.ua', 'djinni': 'djinni.co',
    'grc_ua': 'grc.ua', 'robota_ua': 'robota.ua', 'weworkremotely': 'weworkremotely.com',
    'remoteok': 'remoteok.com', 'jobicy': 'jobicy.com',
}
def utc(value):
    if isinstance(value, str):
        try:
            value = datetime.fromisoformat(value.replace('Z', '+00:00'))
        except ValueError:
            return None
    if not isinstance(value, datetime):
        return None
    return value.astimezone(timezone.utc).replace(tzinfo=None) if value.tzinfo else value

def fresh(value, now=None):
    value = utc(value)
    return value is not None and timedelta(0) <= (now or datetime.utcnow()) - value <= WINDOW

def identity(url):
    p = urlsplit(url)
    return (p.hostname or '').removeprefix('www.'), p.path.rstrip('/')

class Detail(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.ld = None
        self.blocks = []
        self.title = []
        self.words = []
        self.heading = False
        self.pub = None
        self.hidden = False
    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if attrs.get('itemprop')=='datePosted' or attrs.get('property')=='article:published_time':
            self.pub = attrs.get('datetime') or attrs.get('content')
        if tag in ('style', 'script'):
            self.hidden = True
        if tag == 'script' and attrs.get('type','').lower() == 'application/ld+json':
            self.ld = []
        if tag == 'h1':
            self.heading = True
    def handle_endtag(self, tag):
        if tag == 'script' and self.ld is not None:
            try:
                self.blocks.append(json.loads(''.join(self.ld)))
            except ValueError:
                pass
            self.ld = None
        if tag in ('script','style'):
            self.hidden = False
        if tag == 'h1':
            self.heading = False
    def handle_data(self, text):
        if self.ld is not None:
            self.ld.append(text)
        elif not self.hidden:
            self.words.append(text)
            if self.heading:
                self.title.append(text)

def postings(data):
    if isinstance(data, list):
        for v in data:
            yield from postings(v)
    elif isinstance(data, dict):
        types = data.get('@type', [])
        if 'JobPosting' in (types if isinstance(types,list) else [types]):
            yield data
        yield from postings(data.get('@graph', []))

CLOSED = re.compile(r'вакансі[яю]\s+(?:вже\s+)?(?:закрит[аоу]|видален[аоу]|неактивна|в архіві|архівована|прихован[аоу]|знято з публікації)|вакансія більше не актуальна|job (?:has (?:been )?|is )?(?:expired|closed|inactive|archived|no longer available)|no longer accepting applications|position has been filled', re.I)
APPLY = re.compile(r'відгукнути(?:ся|сь)|надіслати резюме|apply (?:now|for|to|on)|send application|подати заявку|відправити резюме', re.I)
def normalize(s):
    return ' '.join(str(s or '').casefold().split())

def inspect_detail(body, url, title, hint, now=None):
    now = now or datetime.utcnow()
    page = Detail()
    page.feed(body)
    words = normalize(' '.join(page.words))
    if CLOSED.search(words):
        return None
    for job in postings(page.blocks):
        if job.get('url') and identity(job['url']) != identity(url):
            continue
        if normalize(title) != normalize(job.get('title')) and not (job.get('url') and identity(job['url']) == identity(url)):
            continue
        end = utc(job.get('validThrough'))
        if job.get('validThrough') and (end is None or end <= now):
            return None
        date = utc(job.get('datePosted')) if job.get('datePosted') else utc(hint)
        return date if fresh(date, now) else None
    hint = utc(page.pub) if page.pub else hint
    heading = normalize(' '.join(page.title))
    if heading and (normalize(title) in heading or heading in normalize(title)) and APPLY.search(words) and fresh(hint, now):
        return utc(hint)
    return None

class SameListing(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if urlsplit(newurl).scheme != 'https' or identity(newurl) != identity(req.full_url):
            raise URLError('different listing')
        return super().redirect_request(req, fp, code, msg, headers, newurl)

_render_state = local()

@contextmanager
def render_session():
    previous = getattr(_render_state, 'stack', None)
    if previous is not None:
        yield
        return
    with ExitStack() as stack:
        _render_state.stack = stack
        _render_state.browser = None
        try:
            yield
        finally:
            _render_state.stack = None
            _render_state.browser = None

def render_detail(url):
    from playwright.sync_api import sync_playwright
    with render_session():
        if _render_state.browser is None:
            engine = _render_state.stack.enter_context(sync_playwright())
            _render_state.browser = engine.chromium.launch()
            _render_state.stack.callback(_render_state.browser.close)
        page = _render_state.browser.new_page(locale='uk-UA')
        try:
            response = page.goto(url, timeout=12000, wait_until='domcontentloaded')
            if not response or response.status != 200:
                return ''
            page.locator('h1, script[type="application/ld+json"]').first.wait_for(state='attached', timeout=5000)
            if urlsplit(page.url).scheme=='https' and identity(page.url)==identity(url):
                return page.content()
            return ''
        finally:
            page.close()

def verify(source, url, title, hint):
    try:
        parsed = urlsplit(url)
        if parsed.scheme != 'https' or parsed.username or parsed.port not in (None,443) or identity(url)[0] != HOSTS.get(source):
            return None
        if hint and not fresh(hint):
            return None
        check(url)
        req = Request(url, headers={'User-Agent':'UaJobHub/2.0', 'Accept':'text/html', 'Accept-Language':'uk,en;q=0.8'})
        with build_opener(SameListing()).open(req, timeout=6) as res:
            if res.status != 200 or res.headers.get_content_type() != 'text/html':
                return None
            raw = res.read(2_000_001)
            if len(raw) > 2_000_000:
                return None
            body = raw.decode(res.headers.get_content_charset() or 'utf-8', 'replace')
            if source in {'grc_ua','robota_ua'} and not re.search(r'<h1\b|application/ld\+json',body,re.I):
                try:
                    body = render_detail(url)
                except Exception as exc:
                    logging.getLogger(__name__).info("JS page unavailable: %s", type(exc).__name__)
                    return None
            return inspect_detail(body, url, title, hint)
    except HTTPError as exc:
        backoff(url,exc)
        return None
    except (OSError, ValueError, LookupError, TypeError):
        return None
