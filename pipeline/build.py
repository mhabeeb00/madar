"""بناء ملفات JSON التي تقرؤها الواجهة."""
import json
import os
from datetime import timedelta

from .enrich import fallback
from .util import iso, parse_iso, utcnow

MAX_ITEMS = 500
VISIBLE_HOURS = 48


def build(state, health, out_dir):
    now = utcnow()
    items = []
    for c in state["clusters"].values():
        pub = parse_iso(c["published"])
        if now - pub > timedelta(hours=VISIBLE_HOURS):
            continue
        ai = c["ai"] or fallback(c)
        orig_lang = c["lang"]
        items.append({
            "id": c["id"],
            "title": ai["title_ar"] or c["title"],
            "title_orig": c["title"] if orig_lang != "ar" else None,
            "short": ai["short"], "long": ai["long"],
            "topic": ai["topic"], "countries": ai["countries"],
            "importance": ai["importance"], "breaking": ai["breaking"],
            "image": c.get("image"), "published": c["published"], "lang": orig_lang,
            "sources": [{"name": s["name"], "type": s["type"], "country": s["country"], "url": s["url"]} for s in c["sources"]],
        })
    items.sort(key=lambda x: x["published"], reverse=True)
    items = items[:MAX_ITEMS]
    data_dir = os.path.join(out_dir, "data")
    os.makedirs(data_dir, exist_ok=True)
    with open(os.path.join(data_dir, "feed.json"), "w", encoding="utf-8") as f:
        json.dump({"updated": iso(now), "count": len(items), "items": items}, f, ensure_ascii=False, separators=(",", ":"))
    with open(os.path.join(data_dir, "health.json"), "w", encoding="utf-8") as f:
        sources = []
        for sid, fe in state["feeds"].items():
            h = health.get(sid, {})
            sources.append({
                "id": sid, "name": fe.get("name"), "country": fe.get("country"),
                "feeds": [{"url": x["url"], "kind": x["kind"]} for x in fe.get("list", [])],
                "status": "no_feed" if not fe.get("list") else ("error" if h.get("error") and not h.get("ok") else "ok"),
                "new_last_run": h.get("new", 0), "last_error": h.get("last_error"),
            })
        json.dump({"updated": iso(now), "sources": sources}, f, ensure_ascii=False, indent=1)
    return len(items)
