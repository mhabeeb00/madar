"""اختبار دون شبكة: خلاصات تجريبية تمر على كل مراحل الخط."""
import json, os, sys, tempfile
sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))
from datetime import datetime, timezone, timedelta
from email.utils import format_datetime
from pipeline import collect, cluster, enrich, build, run, discover
from pipeline.util import tokens

NOW = datetime.now(timezone.utc)
def rss(items):
    body = "".join(
        f"<item><title>{t}</title><link>{l}</link><description>&lt;p&gt;{d}&lt;/p&gt;&lt;img src='https://img.example/{i}.jpg'&gt;</description><pubDate>{format_datetime(NOW - timedelta(minutes=m))}</pubDate></item>"
        for i, (t, l, d, m) in enumerate(items))
    return f"<?xml version='1.0' encoding='UTF-8'?><rss version='2.0'><channel><title>x</title>{body}</channel></rss>".encode()

FEEDS = {
 "https://a.example/rss": rss([
   ("الكويت تعلن عن خطة جديدة لتطوير شبكة الطرق السريعة في البلاد", "https://a.example/n/1?utm_source=x", "تفاصيل الخطة", 10),
   ("مجلس الوزراء الكويتي يقر ميزانية الدولة للعام المقبل", "https://a.example/n/2", "ميزانية", 20)]),
 "https://b.example/rss": rss([
   ("الكويت تعلن خطة جديدة لتطوير شبكة الطرق السريعة", "https://b.example/n/9", "نص أطول عن الخطة الجديدة للطرق السريعة في الكويت", 5),
   ("Oil prices rise as OPEC signals output cut next month", "https://b.example/n/10", "Brent crude climbed", 7),
   ("خبر قديم جدا", "https://b.example/n/11", "قديم", 60*60)]),
}
class R:
    def __init__(s, c, code=200): s.content=c; s.status_code=code; s.headers={"ETag":"e1"}; s.text=c.decode() if isinstance(c,bytes) else c; s.url="x"
class S:
    def get(self, url, **kw):
        if url in FEEDS: return R(FEEDS[url])
        if url == "https://c.example": return R(b"<html><head><link rel='alternate' type='application/rss+xml' href='/rss'></head></html>")
        if url == "https://c.example/rss": return R(rss([("خبر تجريبي من موقع ثالث عن الاقتصاد", "https://c.example/1", "اقتصاد", 3)]))
        return R(b"", 404)

SOURCES = [
 {"id":"a","name":"أ","country":"KW","homepage":"https://a.example","lang":"ar","type":"صحيفة","feeds":["https://a.example/rss"]},
 {"id":"b","name":"ب","country":"SA","homepage":"https://b.example","lang":"ar","type":"صحيفة","feeds":["https://b.example/rss"]},
 {"id":"c","name":"ج","country":"QA","homepage":"https://c.example","lang":"ar","type":"صحيفة"},
]

class FakeBlock: 
    type="text"
    def __init__(s,t): s.text=t
class FakeResp:
    def __init__(s,t): s.content=[FakeBlock(t)]
class FakeClient:
    class messages:
        calls=0
        @classmethod
        def create(cls, **kw):
            cls.calls+=1
            ids=[l.split('id="')[1].split('"')[0] for l in kw["messages"][0]["content"].split("\n") if l.startswith("<article")]
            return FakeResp("```json\n"+json.dumps([{"id":i,"title_ar":"عنوان "+i[:4],"short":"ملخص","long":"ملخص طويل","topic":"اقتصاد","countries":["KW","XX"],"importance":9,"breaking":True} for i in ids], ensure_ascii=False)+"\n```")

def test_all():
    s = S(); state = run.load_state(None)
    run.ensure_feeds(s, SOURCES, state)
    assert state["feeds"]["c"]["list"][0]["url"] == "https://c.example/rss", "feed auto-discovery failed"
    items, health = collect.collect(s, SOURCES, state)
    urls = {i["url"] for i in items}
    assert "https://a.example/n/1" in urls, "utm param not stripped"
    assert not any("n/11" in u for u in urls), "old item should be dropped"
    assert len(items) == 6 - 1, len(items)
    cluster.assign(state, items)
    sizes = sorted(len(c["sources"]) for c in state["clusters"].values())
    assert sizes == [1, 1, 1, 2], sizes   # خبر الطرق من مصدرين صار عنقوداً واحداً
    # إعادة الجمع لا تكرر
    items2, _ = collect.collect(s, SOURCES, state); assert items2 == []
    enrich.enrich(state, FakeClient())
    assert all(c["ai"] for c in state["clusters"].values())
    assert all(c["ai"]["countries"] == ["KW"] and c["ai"]["importance"] == 5 for c in state["clusters"].values())
    out = tempfile.mkdtemp()
    n = build.build(state, health, out)
    d = json.load(open(os.path.join(out, "data", "feed.json"), encoding="utf-8"))
    assert d["count"] == n == 4 and d["items"][0]["published"] >= d["items"][-1]["published"]
    en = [i for i in d["items"] if i["lang"] != "ar"]
    print("OK", n, "items; multi-source:", [len(i["sources"]) for i in d["items"]])
    # بلا مفتاح: وضع احتياطي
    st2 = run.load_state(None); run.ensure_feeds(s, SOURCES, st2)
    it, h = collect.collect(s, SOURCES, st2); cluster.assign(st2, it); enrich.enrich(st2, None)
    n2 = build.build(st2, h, tempfile.mkdtemp()); assert n2 == 4
    print("fallback OK")

if __name__ == "__main__":
    test_all()
