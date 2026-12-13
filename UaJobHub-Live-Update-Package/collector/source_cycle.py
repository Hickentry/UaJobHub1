"""One bounded, independently scheduled scan per source, shared by web and bot."""
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from datetime import datetime, timedelta
import logging
from threading import Lock
from time import monotonic, sleep

from availability import verify, fresh, render_session
from scrapers import ALL_SCRAPERS, ENGLISH_SCRAPERS

log = logging.getLogger(__name__)
sources = ALL_SCRAPERS + ENGLISH_SCRAPERS
states = {}
last_list = {}
list_cache = {}
locks = {cls: Lock() for cls in sources}
INTERVAL = 300

def scan(cls):
    with locks[cls], render_session():
        start = monotonic()
        last, rows, status = states.get(cls, (float('-inf'), [], 'очікує'))
        interval = INTERVAL
        if start-last < interval:
            return [j for j in rows if fresh(j.published_at)], status
        rows = []
        try:
            scraper = cls()
            category = 'english' if cls in ENGLISH_SCRAPERS else 'remote'
            if cls.source_name == 'jobicy' and start-last_list.get(cls,float('-inf')) < 3600:
                candidates = list_cache.get(cls, [])
            else:
                last_list[cls] = start
                list_cache[cls] = []
                candidates = scraper.fetch_jobs(category=category, max_count=40)
                list_cache[cls] = candidates
            seen = set()
            for job in candidates:
                if job.url in seen or (job.published_at and not fresh(job.published_at)):
                    continue
                seen.add(job.url)
                date = verify(job.source, job.url, job.title, job.published_at)
                if date:
                    rows.append(replace(job, published_at=date, checked_at=datetime.utcnow()))
                sleep(0.25)
            status = 'підтверджено' if rows else ('без підтверджених вакансій' if candidates else 'немає карток або змінилася сторінка')
        except Exception as e:
            status = 'джерело недоступне'
            log.warning('%s: %s', cls.source_name, e)
        states[cls] = (monotonic(), rows, status)
        return rows, status

def snapshot():
    with ThreadPoolExecutor(max_workers=len(sources)) as pool:
        results = list(pool.map(scan, sources))
    rows = []
    health = {}
    for cls,(jobs,status) in zip(sources,results):
        rows.extend(j for j in jobs if fresh(j.published_at))
        health[cls.source_label] = {'status':status,'count':len(jobs)}
    return rows, health
