"""Bound requests and respect upstream rate limits across collection and delivery."""
import time
from email.utils import parsedate_to_datetime
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import Request, urlopen
from threading import Lock

_blocked = {}
_lock = Lock()

def check(url):
    with _lock:
        if time.monotonic() < _blocked.get(urlsplit(url).hostname, 0):
            raise URLError('пауза після обмеження джерела')

def backoff(url, error):
    if error.code not in (403,429,503):
        return
    delay = 300
    value = (error.headers or {}).get('Retry-After')
    if value:
        try:
            delay = max(delay,int(value))
        except ValueError:
            try:
                delay = max(delay,parsedate_to_datetime(value).timestamp()-time.time())
            except (ValueError,TypeError,OverflowError):
                pass
    with _lock:
        _blocked[urlsplit(url).hostname] = time.monotonic() + delay

def get(url):
    check(url)
    req = Request(url,headers={'User-Agent':'UaJobHub/2.0','Accept-Language':'uk,en;q=0.8'})
    try:
        with urlopen(req,timeout=12) as response:
            raw = response.read(8_000_001)
            if len(raw)>8_000_000:
                raise ValueError('завелика відповідь джерела')
            return raw
    except HTTPError as exc:
        backoff(url,exc)
        raise
