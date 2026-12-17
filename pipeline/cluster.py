"""دمج الأخبار المتكررة في عنقود واحد بكل مصادره (المرحلة الأولى: تشابه الكلمات)."""
from datetime import timedelta

from .util import iso, parse_iso, tokens, utcnow

SIM_THRESHOLD = 0.5
MIN_SHARED = 3
WINDOW = timedelta(hours=72)


def _sim(a: set, b: set):
    inter = len(a & b)
    if not inter:
        return 0.0, 0
    return inter / len(a | b), inter


def assign(state, new_items):
    clusters = state["clusters"]
    now = utcnow()
    live = [c for c in clusters.values() if now - parse_iso(c["published"]) <= WINDOW]
    for it in sorted(new_items, key=lambda x: x["published"]):
        tk = tokens(it["title"])
        best, best_s = None, 0.0
        for c in live:
            s, shared = _sim(tk, set(c["tokens"]))
            if s > best_s and shared >= MIN_SHARED:
                best, best_s = c, s
        source = {"id": it["src"]["id"], "name": it["src"]["name"], "country": it["src"]["country"], "type": it["src"]["type"], "url": it["url"], "published": it["published"]}
        if best is not None and best_s >= SIM_THRESHOLD:
            if all(s["id"] != source["id"] for s in best["sources"]):
                best["sources"].append(source)
            if not best.get("image") and it["image"]:
                best["image"] = it["image"]
            if len(it["excerpt"]) > len(best["excerpt"]):
                best["excerpt"] = it["excerpt"]
            continue
        c = {
            "id": it["id"], "title": it["title"], "tokens": sorted(tk), "excerpt": it["excerpt"],
            "image": it["image"], "published": it["published"], "lang": it["src"]["lang"],
            "sources": [source], "ai": None, "attempts": 0,
        }
        clusters[c["id"]] = c
        live.append(c)


def prune(state):
    now = utcnow()
    for cid in [k for k, c in state["clusters"].items() if now - parse_iso(c["published"]) > WINDOW]:
        del state["clusters"][cid]
    state["seen"] = {k: v for k, v in state["seen"].items() if now - parse_iso(v) <= timedelta(hours=96)}
