"""كشف خلاصات RSS تلقائياً من الصفحة الرئيسية لكل موقع، دون إدخال يدوي."""
import logging
from urllib.parse import urljoin, urlsplit

import feedparser
from bs4 import BeautifulSoup

log = logging.getLogger("discover")

UA = "MadarBot/0.1 (news aggregator; contact via repository)"
TIMEOUT = 15
COMMON_PATHS = ["/feed", "/feed/", "/rss", "/rss/", "/rss.xml", "/feeds/rss", "/feed.xml", "/atom.xml", "/index.xml"]
FEED_TYPES = ("application/rss+xml", "application/atom+xml", "application/rdf+xml", "text/xml", "application/xml")
GL = {"KW": "KW", "SA": "SA", "AE": "AE", "QA": "QA", "BH": "BH", "OM": "OM", "EG": "EG"}


def _get(session, url):
    try:
        return session.get(url, timeout=TIMEOUT, headers={"User-Agent": UA, "Accept": "*/*"}, allow_redirects=True)
    except Exception as exc:  # noqa: BLE001
        log.debug("get failed %s: %s", url, exc)
        return None


def verify_feed(session, url):
    """يرجع عدد المقالات إذا كان الرابط خلاصة صالحة، وإلا 0."""
    r = _get(session, url)
    if r is None or r.status_code != 200 or not r.content:
        return 0
    parsed = feedparser.parse(r.content)
    return len(parsed.entries)


def discover(session, src, max_feeds=3):
    """يرجع قائمة خلاصات: [{url, kind}] حيث kind = native أو gnews."""
    found, seen = [], set()
    home = src["homepage"]

    def add(url, kind):
        if url in seen or len(found) >= max_feeds:
            return
        seen.add(url)
        n = verify_feed(session, url)
        if n > 0:
            found.append({"url": url, "kind": kind, "entries": n})

    r = _get(session, home)
    candidates = []
    if r is not None and r.status_code == 200:
        soup = BeautifulSoup(r.text, "lxml")
        for link in soup.find_all("link", attrs={"rel": lambda v: v and "alternate" in v}):
            t = (link.get("type") or "").lower()
            if t in FEED_TYPES and link.get("href"):
                candidates.append(urljoin(r.url, link["href"]))
        for a in soup.find_all("a", href=True):
            h = a["href"].lower()
            if ("rss" in h or h.endswith("/feed") or h.endswith("/feed/")) and not h.startswith(("mailto:", "javascript:")):
                candidates.append(urljoin(r.url, a["href"]))
    for c in candidates[:12]:
        add(c, "native")

    if not found:
        parts = urlsplit(home)
        base = f"{parts.scheme}://{parts.netloc}"
        for path in COMMON_PATHS:
            add(base + path, "native")
            if found:
                break

    if not found:  # بديل أخير: أخبار جوجل لنطاق الموقع. أضعف لأن الروابط تمر عبر جوجل.
        domain = urlsplit(home).netloc.replace("www.", "")
        cc = GL.get(src["country"], "KW")
        url = f"https://news.google.com/rss/search?q=site:{domain}&hl=ar&gl={cc}&ceid={cc}:ar"
        add(url, "gnews")
    return found
