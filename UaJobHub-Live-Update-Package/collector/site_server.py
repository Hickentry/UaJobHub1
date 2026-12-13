"""Serve the live snapshot. A disk export is used only for explicit offline presentations."""

import argparse
import json
import logging
import sys
import threading
import time
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse

BASE_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(BASE_DIR))

HTML_PATH = BASE_DIR / "uajobhub.html"
CACHE_PATH = BASE_DIR / "jobs_cache.json"

logger = logging.getLogger("site_server")


class JobsStore:
    """Потокобезпечне сховище вакансій + кеш на диску."""

    def __init__(self, cache_path: Path = CACHE_PATH):
        self.cache_path = cache_path
        self._lock = threading.Lock()
        self.jobs = []
        self.updated_at = None      # ISO-рядок UTC
        self.refreshing = False
        self.last_error = None
        self.sources = {}

    def snapshot(self) -> dict:
        with self._lock:
            from availability import fresh, utc
            from datetime import timedelta
            now = datetime.utcnow()
            jobs = [j for j in self.jobs if fresh(j.get("publishedAt")) and
                    utc(j.get("checkedAt")) and now - utc(j["checkedAt"]) <= timedelta(minutes=12)]
            if jobs:
                status = "ok"
            else:
                status = "loading" if self.refreshing else "empty"
            return {
                "status": status,
                "updatedAt": self.updated_at,
                "count": len(jobs),
                "sources": self.sources,
                "error": self.last_error,
                "jobs": jobs,
            }

    def update(self, jobs: list, sources=None):
        now = datetime.now(timezone.utc).replace(microsecond=0).isoformat()
        with self._lock:
            self.sources = sources or {}
            self.jobs = jobs
            self.updated_at = now
            self.last_error = None
        # Атомарний запис, щоб не залишити напівпорожній файл при збої
        tmp = self.cache_path.with_suffix(".tmp")
        tmp.write_text(
            json.dumps({"updatedAt": now, "jobs": jobs}, ensure_ascii=False),
            encoding="utf-8",
        )
        tmp.replace(self.cache_path)

    def refresh(self, collect_fn) -> bool:
        """Один цикл збору. Замінює попередню вибірку, зокрема порожнім результатом."""
        with self._lock:
            if self.refreshing:
                return False
            self.refreshing = True
        try:
            jobs, sources = collect_fn()
            self.update(jobs, sources)
            return True
        except Exception as e:
            with self._lock:
                self.jobs = []
                self.last_error = str(e)
            logger.error(f"Помилка збору: {e}", exc_info=True)
            return False
        finally:
            with self._lock:
                self.refreshing = False


def background_refresher(store: JobsStore, collect_fn, interval_minutes: float, stop: threading.Event):
    """Перший збір — одразу, якщо кеш відсутній/застарів; далі кожні N хвилин."""
    store.refresh(collect_fn)
    while not stop.wait(interval_minutes * 60):
        store.refresh(collect_fn)


def make_handler(store: JobsStore):
    class Handler(BaseHTTPRequestHandler):
        server_version = "UaJobHub/1.0"

        def log_message(self, fmt, *args):
            logger.debug("%s - %s", self.address_string(), fmt % args)

        def _send(self, code: int, body: bytes, content_type: str, extra_headers=None):
            self.send_response(code)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(body)))
            for k, v in (extra_headers or {}).items():
                self.send_header(k, v)
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self):
            path = urlparse(self.path).path
            try:
                if path in ("/", "/index.html", "/uajobhub.html"):
                    self._send(200, HTML_PATH.read_bytes(), "text/html; charset=utf-8",
                               {"Cache-Control": "no-cache"})
                elif path.startswith("/offline_assets/"):
                    import mimetypes
                    root = (BASE_DIR / "offline_assets").resolve()
                    asset = (BASE_DIR / path.lstrip("/")).resolve()
                    if root not in asset.parents or not asset.is_file():
                        self._send(404, b"", "text/plain")
                        return
                    self._send(200, asset.read_bytes(), mimetypes.guess_type(asset.name)[0] or "application/octet-stream")
                elif path == "/api/jobs":
                    body = json.dumps(store.snapshot(), ensure_ascii=False).encode("utf-8")
                    # CORS дозволяє відкривати uajobhub.html і з file:// (дані публічні)
                    self._send(200, body, "application/json; charset=utf-8",
                               {"Cache-Control": "no-store", "Access-Control-Allow-Origin": "*"})
                elif path == "/healthz":
                    self._send(200, b"ok", "text/plain; charset=utf-8")
                else:
                    self._send(404, "Не знайдено".encode("utf-8"), "text/plain; charset=utf-8")
            except (BrokenPipeError, ConnectionResetError):
                pass
            except FileNotFoundError:
                self._send(500, f"Не знайдено {HTML_PATH.name} поруч із site_server.py".encode("utf-8"),
                           "text/plain; charset=utf-8")

    return Handler


def main():
    parser = argparse.ArgumentParser(description="UaJobHub: сайт + реальні вакансії")
    parser.add_argument("--host", default="127.0.0.1", help="адреса (0.0.0.0 — щоб бачили в мережі)")
    parser.add_argument("--port", type=int, default=8000)
    parser.add_argument("--refresh-minutes", type=float, default=5,
                        help="як часто оновлювати вакансії (джерела мають власні інтервали)")
    parser.add_argument("--once", action="store_true", help="зібрати вакансії в jobs_cache.json і вийти")
    args = parser.parse_args()

    logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(name)s: %(message)s")

    from jobs_collector import collect_jobs   # імпорт тут, щоб --help працював без залежностей

    store = JobsStore()

    if args.once:
        ok = store.refresh(collect_jobs)
        print(f"{'Готово' if ok else 'Не вдалося зібрати'}: {len(store.jobs)} вакансій у {CACHE_PATH.name}")
        return

    stop = threading.Event()
    threading.Thread(
        target=background_refresher,
        args=(store, collect_jobs, args.refresh_minutes, stop),
        daemon=True,
    ).start()

    server = ThreadingHTTPServer((args.host, args.port), make_handler(store))
    logger.info(f"Сайт: http://{'localhost' if args.host in ('127.0.0.1', '0.0.0.0') else args.host}:{args.port}")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        logger.info("Зупинка...")
    finally:
        stop.set()
        server.server_close()


if __name__ == "__main__":
    main()
