from email.utils import parsedate_to_datetime
from xml.etree import ElementTree as ET
from urllib.parse import urlsplit
import re
from availability import utc
from .base import JobData, BaseScraper

def read_feed(raw, source, limit):
    jobs = []
    for e in ET.fromstring(raw).findall('./channel/item'):
        url=(e.findtext('link') or '').strip()
        title=(e.findtext('title') or '').strip()
        if not title or not url:
            continue
        try:
            date=utc(parsedate_to_datetime(e.findtext('pubDate') or ''))
        except (ValueError, TypeError):
            date=None
        company=''
        if source=='dou_ua':
            parts=re.split(r'\s+(?:в|at)\s+',title,maxsplit=1)
            title=parts[0]
            company=parts[1] if len(parts)>1 else ''
            match=re.search(r'/vacancies/(\d+)',url)
            if not match: continue
            ident='dou_'+match[1]
        else:
            if ': ' in title:
                company,title=title.split(': ',1)
            match=re.search(r'/listings/([\w-]+)',url)
            ident=match[1] if match else url
        region=next((n.text for n in e if n.tag.rsplit('}',1)[-1]=='region'),None)
        jobs.append(JobData(ident,source,title,url,company=company, location=region,
            description=BaseScraper._clean_text(e.findtext('description') or '')[:600],
            is_remote=True,published_at=date))
        if len(jobs)>=limit: break
    return jobs
