"""أدوات مساعدة: تطبيع النص العربي، تنظيف الروابط، إزالة وسوم HTML."""
import hashlib
import html
import re
from datetime import datetime, timezone
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from bs4 import BeautifulSoup

_DIAC = re.compile(r"[\u0617-\u061A\u064B-\u0652\u0640]")
_DIGITS = str.maketrans("٠١٢٣٤٥٦٧٨٩۰۱۲۳۴۵۶۷۸۹", "01234567890123456789")
_TRACK = ("utm_", "fbclid", "gclid", "igshid", "ref", "ref_src", "mc_", "_ga")


def norm_text(s: str) -> str:
    s = html.unescape(s or "").translate(_DIGITS)
    s = _DIAC.sub("", s)
    s = re.sub("[إأآا]", "ا", s).replace("ى", "ي").replace("ة", "ه")
    s = re.sub(r"[^\w\s]", " ", s.lower())
    return re.sub(r"\s+", " ", s).strip()


_STOP = {
    norm_text(w)
    for w in "في من على إلى الى عن مع هذا هذه ذلك التي الذي أن إن بعد قبل خلال عند كان كانت قد لا ما هو هي ثم او أو كل بين حول ضد نحو the and for with from that this will after over into".split()
}


def tokens(s: str) -> set:
    return {t for t in norm_text(s).split() if (len(t) >= 3 or t.isdigit()) and t not in _STOP}


def canonical_url(url: str) -> str:
    p = urlsplit((url or "").strip())
    q = [(k, v) for k, v in parse_qsl(p.query, keep_blank_values=False) if not k.lower().startswith(_TRACK)]
    return urlunsplit((p.scheme or "https", p.netloc.lower(), p.path, urlencode(q), ""))


def item_id(url: str) -> str:
    return hashlib.sha1(canonical_url(url).encode()).hexdigest()[:16]


def strip_html(text: str) -> str:
    if not text:
        return ""
    soup = BeautifulSoup(text, "lxml")
    return re.sub(r"\s+", " ", soup.get_text(" ")).strip()


def arabic_ratio(s: str) -> float:
    letters = [c for c in s if c.isalpha()]
    if not letters:
        return 0.0
    return sum(1 for c in letters if "\u0600" <= c <= "\u06FF") / len(letters)


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def iso(dt: datetime) -> str:
    return dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def parse_iso(s: str) -> datetime:
    return datetime.strptime(s, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
