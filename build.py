"""Build the public feed, article pages and RSS from committed JSON files."""

import json
import re
import os
import shutil
import subprocess
import xml.etree.ElementTree as ET
from datetime import datetime
from email.utils import format_datetime
from hashlib import sha256
from html import escape
from pathlib import Path
from urllib.parse import urlsplit
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parent
SITE = "https://feed.zifter.dev"
NAME = "zifter newsfeed"
DESCRIPTION = "Новости технологий и ИИ для инженеров."
# Разделы ленты. Ключ — папка с JSON в репозитории и путь на сайте (/news/, /ideas/).
# Новый раздел = строка здесь + папка с выпусками.
SECTIONS = (
    {"key": "news", "title": "Новости", "description": DESCRIPTION},
    {"key": "ideas", "title": "Идеи", "description": "Идеи бизнеса из разных ниш: по трендам поиска, жалобам клиентов и новым запускам."},
)
NICOSIA = ZoneInfo("Asia/Nicosia")
MONTHS = (
    "января", "февраля", "марта", "апреля", "мая", "июня",
    "июля", "августа", "сентября", "октября", "ноября", "декабря",
)


def required_text(record, key):
    value = record[key]
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{key}: ожидается непустая строка")
    return value


def load_articles(folder):
    articles = []
    for path in sorted((ROOT / folder).glob("*.json")) if (ROOT / folder).is_dir() else []:
        try:
            if not re.fullmatch(r"[a-z0-9]+(?:-[a-z0-9]+)*", path.stem):
                raise ValueError("имя файла должно состоять из a-z, 0-9 и дефисов")
            article = json.loads(path.read_text(encoding="utf-8"))
            for key in ("section", "title", "summary"):
                required_text(article, key)
            published = datetime.fromisoformat(required_text(article, "published_at"))
            if published.utcoffset() is None:
                raise ValueError("published_at должен содержать часовой пояс")
            entries = article["entries"]
            if not isinstance(entries, list) or not entries:
                raise ValueError("entries: ожидается непустой список")
            for entry in entries:
                required_text(entry, "title")
                required_text(entry, "body")
                if "impact" in entry:
                    required_text(entry, "impact")
                for detail in entry.get("details", []):
                    required_text(detail, "label")
                    required_text(detail, "text")
                sources = entry["sources"]
                if not isinstance(sources, list) or not sources:
                    raise ValueError("sources: ожидается хотя бы один публичный источник")
                for source in sources:
                    required_text(source, "label")
                    url = urlsplit(required_text(source, "url"))
                    if url.scheme != "https" or not url.hostname or url.username or url.password:
                        raise ValueError("sources: ожидается публичный HTTPS-адрес")
            article.update(published=published, path=f"/{folder}/{path.stem}/")
            articles.append(article)
        except (KeyError, TypeError, ValueError) as error:
            raise SystemExit(f"{path.name}: {error}") from error
    return sorted(articles, key=lambda article: article["published"], reverse=True)


def build_info():
    """Коммит и время сборки для подвала и /version.json.

    Cloudflare Workers Builds передаёт коммит в WORKERS_CI_COMMIT_SHA, локально берём из git.
    """
    commit = os.environ.get("WORKERS_CI_COMMIT_SHA", "").strip()
    if not commit:
        try:
            commit = subprocess.run(
                ["git", "rev-parse", "HEAD"], cwd=ROOT, capture_output=True, text=True, check=True,
            ).stdout.strip()
        except (OSError, subprocess.CalledProcessError):
            commit = ""
    built = datetime.now(NICOSIA).replace(microsecond=0)
    return {"commit": commit, "built_at": built}


BUILD = build_info()


def footer():
    built = BUILD["built_at"]
    stamp = (
        f'<time datetime="{built.isoformat()}">'
        f'{built.day} {MONTHS[built.month - 1]} {built.year}, {built:%H:%M}</time>'
    )
    commit = BUILD["commit"]
    link = (
        f' · коммит <a href="https://github.com/zifter/newsfeed/commit/{escape(commit)}">'
        f'<code>{escape(commit[:7])}</code></a>'
        if re.fullmatch(r"[0-9a-f]{7,40}", commit) else ""
    )
    return (
        '<a href="https://github.com/zifter/newsfeed">Репозиторий на GitHub</a>'
        f'<span class="build">Обновлено {stamp}{link}</span>'
    )


NAV = "".join(f'<a href="/{section["key"]}/">{section["title"]}</a>' for section in SECTIONS)


def page(title, description, path, body, rss="/rss.xml"):
    return f"""<!doctype html>
<html lang="ru">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover">
  <title>{escape(title)}</title>
  <meta name="description" content="{escape(description)}">
  <link rel="canonical" href="{SITE}{path}">
  <link rel="alternate" href="{rss}" type="application/rss+xml" title="{NAME}">
  <meta name="theme-color" content="#f9f8f3">
  <link rel="manifest" href="/manifest.webmanifest">
  <link rel="apple-touch-icon" href="/icons/icon-192.png">
  <link rel="icon" href="/icons/icon-192.png" type="image/png">
  <link rel="stylesheet" href="/style.css">
  <script defer src="/pwa.js"></script>
</head>
<body>
  <header>
    <a class="brand" href="/">{NAME}</a>
    <nav aria-label="Навигация">{NAV}<a href="{rss}">RSS</a></nav>
  </header>
  <main>{body}</main>
  <footer>{footer()}</footer>
</body>
</html>
"""


def metadata(article):
    published = article["published"].astimezone(NICOSIA)
    date = f"{published.day} {MONTHS[published.month - 1]} {published.year}"
    return (
        f'<p class="meta">{escape(article["section"])} · '
        f'<time datetime="{published.isoformat()}">{date}</time></p>'
    )


def article_body(article):
    entries = []
    for entry in article["entries"]:
        sources = "".join(
            f'<a href="{escape(source["url"])}">{escape(source["label"])}</a>'
            for source in entry["sources"]
        )
        impact = (
            f'<p><strong>Для команды.</strong> {escape(entry["impact"])}</p>'
            if "impact" in entry else ""
        )
        details = "".join(
            f'<p><strong>{escape(detail["label"])}.</strong> {escape(detail["text"])}</p>'
            for detail in entry.get("details", [])
        )
        entries.append(
            f'<li><h2>{escape(entry["title"])}</h2><p>{escape(entry["body"])}</p>'
            f'{details}{impact}<p class="sources"><span>Источники:</span>{sources}</p></li>'
        )
    return (
        f'<article>{metadata(article)}<h1>{escape(article["title"])}</h1>'
        f'<p class="lede">{escape(article["summary"])}</p>'
        f'<ul class="entries">{"".join(entries)}</ul></article>'
    )


def listing(articles):
    if not articles:
        return "<p>Выпуски появятся здесь после публикации.</p>"
    cards = []
    for article in articles:
        cards.append(
            f'<li>{metadata(article)}'
            f'<h2><a href="{article["path"]}">{escape(article["title"])}</a></h2>'
            f'<p>{escape(article["summary"])}</p></li>'
        )
    return f'<ul class="feed">{"".join(cards)}</ul>'


def write_rss(articles, target, title=NAME, link=SITE, description=DESCRIPTION):
    rss = ET.Element("rss", version="2.0")
    channel = ET.SubElement(rss, "channel")
    for key, value in {
        "title": title, "link": link, "description": description, "language": "ru",
    }.items():
        ET.SubElement(channel, key).text = value
    for article in articles[:30]:
        item = ET.SubElement(channel, "item")
        url = SITE + article["path"]
        for key, value in {
            "title": article["title"],
            "link": url,
            "guid": url,
            "description": article["summary"],
            "pubDate": format_datetime(article["published"]),
            "category": article["section"],
        }.items():
            ET.SubElement(item, key).text = value
    ET.indent(rss)
    ET.ElementTree(rss).write(target, encoding="utf-8", xml_declaration=True)


def write_service_worker(articles, dist):
    shell = {
        "/": "index.html",
        **{f'/{section["key"]}/': f'{section["key"]}/index.html' for section in SECTIONS},
        "/offline/": "offline/index.html",
        "/style.css": "style.css",
        "/pwa.js": "pwa.js",
        "/manifest.webmanifest": "manifest.webmanifest",
        "/icons/icon-192.png": "icons/icon-192.png",
        "/icons/icon-512.png": "icons/icon-512.png",
        "/icons/maskable-512.png": "icons/maskable-512.png",
    }
    if articles:
        latest = articles[0]["path"]
        shell[latest] = f"{latest.strip('/')}/index.html"
    worker = dist / "sw.js"
    template = worker.read_text(encoding="utf-8")
    bundle = sha256(template.encode("utf-8"))
    for source in shell.values():
        bundle.update(sha256((dist / source).read_bytes()).digest())
    worker.write_text(
        template.replace("__SHELL_VERSION__", json.dumps(bundle.hexdigest()[:16]))
        .replace("__SHELL_URLS__", json.dumps(list(shell))),
        encoding="utf-8",
    )


def write_page(dist, path, html):
    target = dist / path.strip("/") / "index.html" if path != "/" else dist / "index.html"
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(html, encoding="utf-8")


def build():
    dist = ROOT / "dist"
    if dist.exists():
        shutil.rmtree(dist)
    shutil.copytree(ROOT / "static", dist)

    everything = []
    for section in SECTIONS:
        key, title, description = section["key"], section["title"], section["description"]
        items = load_articles(key)
        everything += items
        rss = f"/{key}/rss.xml"
        write_page(dist, f"/{key}/", page(
            f"{title} — {NAME}", description, f"/{key}/",
            f'<h1>{escape(title)}</h1><p class="lede">{escape(description)}</p>{listing(items)}', rss,
        ))
        for item in items:
            write_page(dist, item["path"], page(
                f'{item["title"]} — {NAME}', item["summary"], item["path"], article_body(item), rss,
            ))
        write_rss(items, dist / key / "rss.xml", f"{title} — {NAME}", f"{SITE}/{key}/", description)
        print(f"{title}: {len(items)}")

    everything.sort(key=lambda article: article["published"], reverse=True)
    home = f'<h1>Лента</h1><p class="lede">{DESCRIPTION}</p>{listing(everything[:20])}'
    write_page(dist, "/", page(NAME, DESCRIPTION, "/", home))
    write_page(dist, "/offline/", page(
        f"Офлайн — {NAME}", DESCRIPTION, "/offline/",
        '<h1>Выпуск пока недоступен офлайн</h1>'
        '<p>Откройте его с интернетом. Пока можно вернуться на <a href="/">главную</a>.</p>',
    ))
    write_rss(everything, dist / "rss.xml")
    (dist / "version.json").write_text(json.dumps({
        "commit": BUILD["commit"], "built_at": BUILD["built_at"].isoformat(),
    }, ensure_ascii=False) + "\n", encoding="utf-8")
    write_service_worker(everything, dist)


if __name__ == "__main__":
    build()
