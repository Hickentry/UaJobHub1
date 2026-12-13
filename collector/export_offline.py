"""
export_offline.py — робить ОФЛАЙН-версію сайту для презентації.

Результат: папка site_offline/ з index.html, яку достатньо відкрити
подвійним кліком у будь-якому браузері. На комп'ютері для показу НЕ потрібні
ні Python, ні інтернет, ні встановлення чогось: реальні вакансії вбудовані в
сторінку, а Tailwind, шрифт Inter та іконки лежать поруч (offline_assets/).

Використання (на вашому комп'ютері, де працює Python):
    python site_server.py --once        # зібрати свіжі вакансії у jobs_cache.json
    python export_offline.py            # створити site_offline/
Потім скопіюйте папку site_offline на флешку (або в хмару) і відкрийте index.html.

Опції:  --jobs шлях/до/jobs_cache.json   --out site_offline
"""

import argparse
import json
import re
import shutil
import sys
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
TEMPLATE = BASE_DIR / "uajobhub.html"
ASSETS = BASE_DIR / "offline_assets"


def strip_cdn(html: str) -> str:
    """Прибирає три CDN-залежності шаблону (Tailwind, Google Fonts, Phosphor)."""
    return re.sub(r'^[ \t]*<link rel="stylesheet" href="offline_assets/[^"]+">\n', '', html, flags=re.M)


def js_json(data) -> str:
    """JSON, безпечний для вставки в <script> (без </script>, U+2028/2029)."""
    text = json.dumps(data, ensure_ascii=False, separators=(",", ":"))
    return text.replace("</", "<\\/").replace("\u2028", "\\u2028").replace("\u2029", "\\u2029")


def build(jobs_path: Path, out_dir: Path) -> int:
    if not ASSETS.is_dir():
        raise SystemExit(f"Немає папки {ASSETS.name}/ — скопіюйте її з проєкту поруч із цим скриптом.")
    try:
        snapshot = json.loads(jobs_path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        raise SystemExit(f"Не знайдено {jobs_path.name}. Спершу зберіть вакансії:  python site_server.py --once")
    jobs = snapshot.get("jobs") or []
    if not jobs:
        raise SystemExit(f"У {jobs_path.name} немає вакансій — запустіть python site_server.py --once ще раз.")

    html = strip_cdn(TEMPLATE.read_text(encoding="utf-8"))
    head_inject = (
        '    <link rel="stylesheet" href="assets/tailwind.css">\n'
        '    <link rel="stylesheet" href="assets/fonts/inter.css">\n'
        '    <link rel="stylesheet" href="assets/icons/phosphor.css">\n'
        "    <script>\n"
        "        window.__OFFLINE__ = true;\n"
        f"        window.__JOBS_SNAPSHOT__ = {js_json({'updatedAt': snapshot.get('updatedAt'), 'jobs': jobs})};\n"
        "    </script>\n"
    )
    html, n = re.subn(r"(<title>.*?</title>\n)", lambda m: m.group(1) + head_inject, html, count=1, flags=re.DOTALL)
    if n != 1:
        raise SystemExit("Не знайдено <title> у шаблоні")

    if out_dir.exists():
        shutil.rmtree(out_dir)
    out_dir.mkdir(parents=True)
    shutil.copytree(ASSETS, out_dir / "assets")
    (out_dir / "index.html").write_text(html, encoding="utf-8")
    return len(jobs)


def main():
    parser = argparse.ArgumentParser(description="Офлайн-версія сайту UaJobHub для презентації")
    parser.add_argument("--jobs", type=Path, default=BASE_DIR / "jobs_cache.json")
    parser.add_argument("--out", type=Path, default=BASE_DIR / "site_offline")
    args = parser.parse_args()

    count = build(args.jobs, args.out)
    print(f"Готово: {count} вакансій -> {args.out / 'index.html'}")
    print("Скопіюйте папку на флешку і відкрийте index.html у браузері — інтернет і Python не потрібні.")


if __name__ == "__main__":
    sys.exit(main())
