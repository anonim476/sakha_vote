"""Подготовить сайт к размещению: скрипты каждой страницы — в один файл с хешем в имени, к стилям — версия.

Меньше запросов — быстрее первая загрузка, а файлы с хешем браузер может хранить долго.
Запуск на сервере:  python3 build_static.py /srv/golos/frontend
"""
import hashlib
import re
import sys
from pathlib import Path

ROOT = Path(sys.argv[1]).resolve()
PAGES = {"index.html": "app", "moderation.html": "moderation", "404.html": "errors", "500.html": "errors", "503.html": "errors"}
SCRIPT = re.compile(r'<script src="([^"]+)"></script>\n?')
STYLE = re.compile(r'href="(/?css/[^"?]+\.css)"')


def digest(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:10]


def bundle(page: Path, name: str) -> None:
    html = page.read_text(encoding="utf-8")
    sources = [s for s in SCRIPT.findall(html) if not s.startswith(("http:", "https:", "//"))]
    if sources:
        code = "\n;\n".join((ROOT / s.lstrip("/")).read_text(encoding="utf-8") for s in sources)
        target = f"js/{name}.{digest(code)}.js"
        (ROOT / target).write_text(code, encoding="utf-8")
        prefix = "/" if sources[0].startswith("/") else ""
        first = True

        def replace(match):
            nonlocal first
            if match.group(1) not in sources:
                return match.group(0)
            if first:
                first = False
                return f'<script src="{prefix}{target}"></script>\n'
            return ""

        html = SCRIPT.sub(replace, html)
    html = STYLE.sub(lambda m: f'href="{m.group(1)}?v={digest((ROOT / m.group(1).lstrip("/")).read_text(encoding="utf-8"))}"', html)
    page.write_text(html, encoding="utf-8")


for file_name, bundle_name in PAGES.items():
    page = ROOT / file_name
    if page.is_file():
        bundle(page, bundle_name)
        print("собрано:", file_name)
