"""جمع الأخبار الجديدة من الخلاصات بالتوازي مع GET شرطي (ETag)."""
import logging
import re
from calendar import timegm
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone

import feedparser

from .discover import TIMEOUT, UA
from .util import canonical_url, item_id, iso, parse_iso, strip_html, utcnow

log = logging.getLogger("collect")

MAX_AGE = timedelta(hours=48)
MAX_NEW_PER_FEED = 60
BACKOFF_MIN, BACKOFF_MAX = 15, 120  # دقائق: عند الحجب المؤقت نمهل المصدر ونضاعف المهلة
BACKOFF_CODES = (403, 429, 500, 502, 503, 504)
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
        return {"status": "error", "error": str(exc)[:120], "entries": [], "backoff": True}
    if r.status_code == 304:
        return {"status": "ok", "entries": [], "etag": feed_state.get("etag"), "modified": feed_state.get("modified")}
    if r.status_code != 200:
        res = {"status": "error", "error": f"http {r.status_code}", "entries": [], "backoff": r.status_code in BACKOFF_CODES}
        try:
            res["retry_after"] = int(r.headers.get("Retry-After", ""))
        except (TypeError, ValueError):
            pass
        return res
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
        if fs.get("next") and parse_iso(fs["next"]) > now:  # في مهلة بعد حجب سابق: لا نزعج الموقع
            return job, {"status": "error", "error": fs.get("last_error") or "backoff", "entries": [], "skipped": True}
        res = fetch_one(session, src, feed, fs)
        if res["status"] == "ok":
            fs["backoff"], fs["next"], fs["last_error"] = 0, None, None
        elif res.get("backoff"):
            wait = max(BACKOFF_MIN, min(BACKOFF_MAX, (fs.get("backoff") or BACKOFF_MIN / 2) * 2))
            if res.get("retry_after"):
                wait = max(wait, min(BACKOFF_MAX, res["retry_after"] / 60))
            fs["backoff"], fs["next"], fs["last_error"] = wait, iso(now + timedelta(minutes=wait)), res["error"]
        return job, res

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
