"""Build the public feed, article pages and RSS from committed JSON files."""

import json
import re
import shutil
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


def load_articles():
    articles = []
    for path in sorted((ROOT / "articles").glob("*.json")):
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
                sources = entry["sources"]
                if not isinstance(sources, list) or not sources:
                    raise ValueError("sources: ожидается хотя бы один публичный источник")
                for source in sources:
                    required_text(source, "label")
                    url = urlsplit(required_text(source, "url"))
                    if url.scheme != "https" or not url.hostname or url.username or url.password:
                        raise ValueError("sources: ожидается публичный HTTPS-адрес")
            article.update(published=published, path=f"/articles/{path.stem}/")
            articles.append(article)
        except (KeyError, TypeError, ValueError) as error:
            raise SystemExit(f"{path.name}: {error}") from error
    return sorted(articles, key=lambda article: article["published"], reverse=True)


def page(title, description, path, body):
    return f"""<!doctype html>
<html lang="ru">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>{escape(title)}</title>
  <meta name="description" content="{escape(description)}">
  <link rel="canonical" href="{SITE}{path}">
  <link rel="alternate" href="/rss.xml" type="application/rss+xml" title="{NAME}">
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
    <nav aria-label="Навигация"><a href="/archive/">Архив</a><a href="/rss.xml">RSS</a></nav>
  </header>
  <main>{body}</main>
  <footer><a href="https://github.com/zifter/newsfeed">Репозиторий на GitHub</a></footer>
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
        entries.append(
            f'<li><h2>{escape(entry["title"])}</h2><p>{escape(entry["body"])}</p>'
            f'{impact}<p class="sources">{sources}</p></li>'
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


def write_rss(articles, target):
    rss = ET.Element("rss", version="2.0")
    channel = ET.SubElement(rss, "channel")
    for key, value in {
        "title": NAME, "link": SITE, "description": DESCRIPTION, "language": "ru",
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
        "/archive/": "archive/index.html",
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


def build():
    articles = load_articles()
    dist = ROOT / "dist"
    if dist.exists():
        shutil.rmtree(dist)
    shutil.copytree(ROOT / "static", dist)
    home = f'<h1>Лента новостей</h1><p class="lede">{DESCRIPTION}</p>{listing(articles[:20])}'
    (dist / "index.html").write_text(page(NAME, DESCRIPTION, "/", home), encoding="utf-8")
    (dist / "archive").mkdir()
    archive = page(f"Архив — {NAME}", DESCRIPTION, "/archive/", f"<h1>Архив</h1>{listing(articles)}")
    (dist / "archive" / "index.html").write_text(archive, encoding="utf-8")
    for article in articles:
        target = dist / article["path"].strip("/") / "index.html"
        target.parent.mkdir(parents=True)
        target.write_text(
            page(f'{article["title"]} — {NAME}', article["summary"], article["path"], article_body(article)),
            encoding="utf-8",
        )
    offline = page(
        f"Офлайн — {NAME}", DESCRIPTION, "/offline/",
        '<h1>Выпуск пока недоступен офлайн</h1>'
        '<p>Откройте его с интернетом. Пока можно вернуться на <a href="/">главную</a>.</p>',
    )
    (dist / "offline").mkdir()
    (dist / "offline" / "index.html").write_text(offline, encoding="utf-8")
    write_rss(articles, dist / "rss.xml")
    write_service_worker(articles, dist)
    print(f"Собрано выпусков: {len(articles)}")


if __name__ == "__main__":
    build()
