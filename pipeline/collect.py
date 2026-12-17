"""جمع الأخبار الجديدة من الخلاصات بالتوازي مع GET شرطي (ETag)."""
import logging
import re
from calendar import timegm
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone

import feedparser

from .discover import TIMEOUT, UA
from .util import canonical_url, item_id, iso, strip_html, utcnow

log = logging.getLogger("collect")

MAX_AGE = timedelta(hours=48)
MAX_NEW_PER_FEED = 60
IMG_RE = re.compile(r"<img[^>]+src=[\"']([^\"']+)[\"']", re.I)


def pick_image(e):
    for key in ("media_thumbnail", "media_content"):
        for m in e.get(key, []) or []:
            if m.get("url"):
                return m["url"]
    for enc in e.get("enclosures", []) or []:
        if (enc.get("type") or "").startswith("image") and enc.get("href"):
            return enc["href"]
    for blob in (e.get("summary"), (e.get("content") or [{}])[0].get("value")):
        if blob:
            m = IMG_RE.search(blob)
            if m:
                return m.group(1)
    return None


def entry_to_item(e, src, now):
    link = e.get("link")
    title = strip_html(e.get("title", ""))
    if not link or not title:
        return None
    ts = e.get("published_parsed") or e.get("updated_parsed")
    pub = datetime.fromtimestamp(timegm(ts), timezone.utc) if ts else now
    if pub > now + timedelta(hours=1):
        pub = now
    if now - pub > MAX_AGE:
        return None
    body = e.get("summary") or ((e.get("content") or [{}])[0].get("value")) or ""
    return {
        "id": item_id(link),
        "url": canonical_url(link),
        "title": title,
        "excerpt": strip_html(body)[:700],
        "image": pick_image(e),
        "published": iso(pub),
        "src": {"id": src["id"], "name": src["name"], "country": src["country"], "type": src["type"], "lang": src["lang"]},
    }


def fetch_one(session, src, feed, feed_state):
    headers = {"User-Agent": UA}
    if feed_state.get("etag"):
        headers["If-None-Match"] = feed_state["etag"]
    if feed_state.get("modified"):
        headers["If-Modified-Since"] = feed_state["modified"]
    try:
        r = session.get(feed["url"], headers=headers, timeout=TIMEOUT)
    except Exception as exc:  # noqa: BLE001
        return {"status": "error", "error": str(exc)[:120], "entries": []}
    if r.status_code == 304:
        return {"status": "ok", "entries": [], "etag": feed_state.get("etag"), "modified": feed_state.get("modified")}
    if r.status_code != 200:
        return {"status": "error", "error": f"http {r.status_code}", "entries": []}
    parsed = feedparser.parse(r.content)
    return {
        "status": "ok",
        "entries": parsed.entries,
        "etag": r.headers.get("ETag"),
        "modified": r.headers.get("Last-Modified"),
    }


def collect(session, sources, state, workers=12):
    """يرجع (عناصر جديدة، صحة المصادر). يحدّث state['feeds'] بقيم ETag."""
    now = utcnow()
    jobs = []
    for src in sources:
        for feed in state["feeds"].get(src["id"], {}).get("list", []):
            jobs.append((src, feed))
    new_items, health = [], {}
    seen = state["seen"]

    def work(job):
        src, feed = job
        fs = state["feeds"][src["id"]].setdefault("http", {}).setdefault(feed["url"], {})
        return job, fetch_one(session, src, feed, fs)

    with ThreadPoolExecutor(max_workers=workers) as pool:
        for (src, feed), res in pool.map(work, jobs):
            h = health.setdefault(src["id"], {"name": src["name"], "country": src["country"], "ok": 0, "error": 0, "new": 0, "last_error": None})
            if res["status"] != "ok":
                h["error"] += 1
                h["last_error"] = res.get("error")
                continue
            h["ok"] += 1
            fs = state["feeds"][src["id"]]["http"][feed["url"]]
            fs["etag"], fs["modified"] = res.get("etag"), res.get("modified")
            count = 0
            for e in res["entries"]:
                item = entry_to_item(e, src, now)
                if item is None or item["id"] in seen:
                    continue
                seen[item["id"]] = item["published"]
                new_items.append(item)
                count += 1
                if count >= MAX_NEW_PER_FEED:
                    break
            h["new"] += count
    log.info("collected %d new items from %d feeds", len(new_items), len(jobs))
    return new_items, health
