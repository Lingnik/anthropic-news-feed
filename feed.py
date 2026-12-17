"""Owns the build of feed.xml: anthropic.com posts from its sitemap and Alignment Science blog posts, merged with X posts."""
import email.utils
import html
import json
import re
import sys
import time
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from xml.sax.saxutils import escape

SITEMAP = "https://www.anthropic.com/sitemap.xml"
SITE = "https://www.anthropic.com/"
NEWS = SITE + "news/"
SECTIONS = ("news/", "research/", "features/", "institute/", "podcast/", "physical-ai/")
SKIP = ("research/team/",)
TOP_LEVEL = "(top level)"
ALIGNMENT = "https://alignment.anthropic.com/"
HERE = Path(__file__).resolve().parent
SEEN = HERE / "seen.json"
X_SEEN = HERE / "x_seen.json"
FEED = HERE / "feed.xml"
MAX_ITEMS = 50
MAX_FETCH = 400
PAUSE_S = 0.5
UA = "anthropic-news-feed (+https://github.com/Lingnik/anthropic-news-feed)"


def get(url: str) -> str:
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=30) as r:
        return r.read().decode("utf-8", "replace")


def post_urls(sitemap: str) -> list[str]:
    out = set()
    for url in re.findall(r"<loc>\s*([^<\s]+)\s*</loc>", sitemap):
        path = url[len(SITE):].strip("/") if url.startswith(SITE) else ""
        if not path or path + "/" in SECTIONS or path.startswith(SKIP):
            continue
        if "/" not in path or path.startswith(SECTIONS):
            out.add(url)
    return sorted(out)


def alignment_urls(home: str) -> list[str]:
    links = re.findall(r'href="(20\d\d/[a-z0-9-]+/)(?:index\.html)?"', home)
    return sorted({ALIGNMENT + link for link in links})


def source(url: str) -> str:
    if not url.startswith(SITE):
        return url.split("/", 3)[2]
    path = url[len(SITE):].strip("/")
    return path.split("/")[0] + "/" if "/" in path else TOP_LEVEL


def backfill(seen: dict, urls: list[str], now: float) -> int:
    known = {source(u) for u in seen}
    old = [u for u in urls if u not in seen and source(u) not in known]
    stamp = datetime.fromtimestamp(now, timezone.utc).isoformat()
    for url in old:
        seen[url] = {"backfill": True, "first_seen": stamp}
    return len(old)


def meta(page: str, key: str) -> str:
    for tag in re.findall(r"<meta\s[^>]*>", page):
        if re.search(rf'(property|name)="{re.escape(key)}"', tag):
            m = re.search(r'content="([^"]*)"', tag)
            if m:
                return html.unescape(m.group(1)).strip()
    return ""


def post_info(url: str, page: str, now: float) -> dict:
    title = meta(page, "og:title")
    if not title:
        m = re.search(r"<title>(.*?)</title>", page, re.S)
        title = html.unescape(m.group(1)).strip() if m else url.rsplit("/", 1)[-1]
    published = meta(page, "article:published_time")
    return {"title": title,
            "description": meta(page, "og:description") or meta(page, "description"),
            "published": published,
            "first_seen": datetime.fromtimestamp(now, timezone.utc).isoformat()}


def when(info: dict) -> datetime:
    for key in ("published", "first_seen"):
        try:
            d = datetime.fromisoformat(info[key].replace("Z", "+00:00"))
            return d if d.tzinfo else d.replace(tzinfo=timezone.utc)
        except (KeyError, ValueError):
            continue
    return datetime.fromtimestamp(0, timezone.utc)


def render(seen: dict, now: float) -> str:
    posts = [kv for kv in seen.items() if not kv[1].get("backfill")]
    items = sorted(posts, key=lambda kv: when(kv[1]), reverse=True)[:MAX_ITEMS]
    newest = when(items[0][1]) if items else datetime.fromtimestamp(now, timezone.utc)
    out = ['<?xml version="1.0" encoding="UTF-8"?>',
           '<rss version="2.0"><channel>',
           "<title>Anthropic News</title>",
           f"<link>{NEWS}</link>",
           "<description>Posts from anthropic.com (news, research, launches and features) and the "
           "Alignment Science blog, and from the X accounts in x-accounts.txt. Unofficial.</description>",
           f"<lastBuildDate>{email.utils.format_datetime(newest)}</lastBuildDate>"]
    for url, info in items:
        out += ["<item>",
                f"<title>{escape(info.get('title') or url)}</title>",
                f"<link>{escape(url)}</link>",
                f'<guid isPermaLink="true">{escape(url)}</guid>',
                f"<pubDate>{email.utils.format_datetime(when(info))}</pubDate>"]
        if info.get("description"):
            out.append(f"<description>{escape(info['description'])}</description>")
        out.append("</item>")
    out.append("</channel></rss>")
    return "\n".join(out) + "\n"


def update(seen: dict, urls: list[str], fetch, now: float) -> int:
    new = [u for u in urls if u not in seen]
    for url in new[:MAX_FETCH]:
        try:
            seen[url] = post_info(url, fetch(url), now)
            time.sleep(PAUSE_S)
        except OSError as e:
            print(f"skip {url}: {e}", file=sys.stderr)
    return len(new)


def main() -> int:
    now = time.time()
    seen = json.loads(SEEN.read_text()) if SEEN.exists() else {}
    urls = post_urls(get(SITEMAP))
    try:
        urls += alignment_urls(get(ALIGNMENT))
    except OSError as e:
        print(f"skip {ALIGNMENT}: {e}", file=sys.stderr)
    kept = backfill(seen, urls, now)
    new = update(seen, urls, get, now)
    SEEN.write_text(json.dumps(seen, indent=1, sort_keys=True) + "\n")
    x_items = json.loads(X_SEEN.read_text()).get("items", {}) if X_SEEN.exists() else {}
    FEED.write_text(render({**seen, **x_items}, now))
    print(f"{new} new, {kept} kept as seen from a new source, {len(seen)} known")
    return 0


if __name__ == "__main__":
    sys.exit(main())
