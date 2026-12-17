"""نقطة التشغيل: كشف الخلاصات، جمع، دمج، إثراء، بناء.

python -m pipeline.run --state out/data/state.json --out out
"""
import argparse
import json
import logging
import os
import sys

import requests

from . import build as build_mod
from . import cluster, collect, discover, enrich
from .util import iso, parse_iso, utcnow

log = logging.getLogger("run")
DISCOVER_PER_RUN = 20
RETRY_HOURS = 24


def load_state(path):
    base = {"feeds": {}, "seen": {}, "clusters": {}, "ai_count": {}}
    if path and os.path.exists(path):
        try:
            with open(path, encoding="utf-8") as f:
                base.update(json.load(f))
        except Exception as exc:  # noqa: BLE001
            log.warning("state unreadable, starting fresh: %s", exc)
    return base


def save_state(state, path):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(state, f, ensure_ascii=False, separators=(",", ":"))


def ensure_feeds(session, sources, state):
    now = utcnow()
    todo = 0
    for src in sources:
        fe = state["feeds"].setdefault(src["id"], {"name": src["name"], "country": src["country"], "list": [], "checked": None})
        fe["name"], fe["country"] = src["name"], src["country"]
        if src.get("feeds") and not fe["list"]:
            fe["list"] = [{"url": u, "kind": "native"} for u in src["feeds"]]
            fe["checked"] = iso(now)
            continue
        stale = fe["checked"] is None or fe.get("v") != discover.VERSION or (now - parse_iso(fe["checked"])).total_seconds() > RETRY_HOURS * 3600
        if fe["list"] or not stale:
            continue
        if todo >= DISCOVER_PER_RUN:
            continue
        todo += 1
        fe["list"] = discover.discover(session, src)
        fe["checked"] = iso(now)
        fe["v"] = discover.VERSION
        log.info("discover %s -> %d feeds", src["id"], len(fe["list"]))


def make_client():
    client = enrich.make_client()
    if client is None:
        log.warning("no AI key set: running without AI enrichment")
    else:
        log.info("AI provider: %s model: %s", client.name, client.model)
    return client


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--state", default="out/data/state.json")
    ap.add_argument("--out", default="out")
    ap.add_argument("--sources", default="sources.json")
    args = ap.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(message)s")

    with open(args.sources, encoding="utf-8") as f:
        sources = json.load(f)
    state = load_state(args.state)
    session = requests.Session()

    ensure_feeds(session, sources, state)
    new_items, health = collect.collect(session, sources, state)
    cluster.assign(state, new_items)
    enrich.enrich(state, make_client())
    cluster.prune(state)
    n = build_mod.build(state, health, args.out)
    save_state(state, args.state)
    log.info("done: %d new items, %d visible clusters", len(new_items), n)
    return 0


if __name__ == "__main__":
    sys.exit(main())
