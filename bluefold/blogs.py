"""Posts from the public feeds of labs and engineering teams. Only an explicit refresh contacts them."""

import datetime
import email.utils
import html
import http.client
import re
import time
import urllib.error
import urllib.request
import xml.etree.ElementTree as ET
import zlib
from concurrent.futures import ThreadPoolExecutor
from urllib.parse import urlsplit

from . import __version__, topics

# These sites offer no feed of their own. The project below reads their public pages (MIT, github.com/Olshansk/rss-feeds).
_MADE = "https://raw.githubusercontent.com/Olshansk/rss-feeds/main/feeds/feed_"
# Name, the site its posts must be on, its feeds, and what it mostly writes about when a title does not say.
SOURCES = (
    ("Anthropic", "anthropic.com", (_MADE + "anthropic_engineering.xml", _MADE + "anthropic_research.xml"), None),
    ("OpenAI", "openai.com", ("https://openai.com/news/rss.xml",), None),
    ("Google DeepMind", "deepmind.google", ("https://deepmind.google/blog/rss.xml",), None),
    ("Google Research", "research.google", ("https://research.google/blog/rss/",), None),
    ("Microsoft Research", "microsoft.com", ("https://www.microsoft.com/en-us/research/feed/",), None),
    ("Meta Engineering", "fb.com", ("https://engineering.fb.com/category/ml-applications/feed/",), None),
    ("Mistral AI", "mistral.ai", ("https://mistral.ai/news/rss",), None),
    ("Ai2", "allenai.org", ("https://allenai.org/rss.xml",), None),
    ("Hugging Face", "huggingface.co", ("https://huggingface.co/blog/feed.xml",), None),
    ("PyTorch", "pytorch.org", ("https://pytorch.org/feed/",), None),
    ("vLLM", "vllm.ai", ("https://vllm.ai/blog/rss.xml",), "inference"),
    ("NVIDIA", "nvidia.com", ("https://developer.nvidia.com/blog/feed",), None),
    ("Together AI", "together.ai", ("https://www.together.ai/blog/rss.xml",), "inference"),
    ("LangChain", "langchain.com", ("https://www.langchain.com/blog/rss.xml",), "agents"),
    ("METR", "metr.org", ("https://metr.org/feed.xml",), "evaluation"),
    ("Epoch AI", "epochai.substack.com", ("https://epochai.substack.com/feed",), None),
    ("EleutherAI", "eleuther.ai", ("https://blog.eleuther.ai/index.xml",), None),
    ("BAIR", "berkeley.edu", ("https://bair.berkeley.edu/blog/feed.xml",), None),
    ("Interconnects", "interconnects.ai", ("https://www.interconnects.ai/feed",), None),
    ("Ahead of AI", "sebastianraschka.com", ("https://magazine.sebastianraschka.com/feed",), None),
    ("Lil’Log", "lilianweng.github.io", ("https://lilianweng.github.io/index.xml",), None),
    ("Hamel Husain", "hamel.dev", ("https://hamel.dev/index.xml",), None),
    ("Eugene Yan", "eugeneyan.com", ("https://eugeneyan.com/rss/",), None),
)
MAX_BYTES = 12_000_000
NEWEST, OLDEST = 20, datetime.timedelta(days=540)
_DOCTYPE = re.compile(rb"\s*(?:<\?.*?\?>|<!--.*?-->|\s)*<!DOCTYPE", re.S | re.I)
_FAILURES = (OSError, http.client.HTTPException, ValueError, ET.ParseError, zlib.error, RecursionError)


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None


def _read(url):
    headers = {"User-Agent": f"Bluefold/{__version__} (+https://github.com/bluefold-ai/bluefold)", "Accept-Encoding": "gzip"}
    data, deadline = bytearray(), time.monotonic() + 20
    with urllib.request.build_opener(_NoRedirect).open(urllib.request.Request(url, headers=headers), timeout=10) as answer:
        while part := answer.read1(65536):
            data += part
            if len(data) > MAX_BYTES or time.monotonic() > deadline:
                raise ValueError("The feed is too large or too slow")
        packed = answer.headers.get("Content-Encoding", "") == "gzip"
    if not packed:
        return bytes(data)
    reader = zlib.decompressobj(16 + zlib.MAX_WBITS)
    text = reader.decompress(bytes(data), MAX_BYTES + 1)
    if len(text) > MAX_BYTES or not reader.eof:
        raise ValueError("The feed is too large or cut off")
    return text


def _plain(value, limit):
    """The words of a title or summary, without its markup."""
    text = re.sub(r"<(script|style)\b.*?</\1>|<[^>]*>", " ", html.unescape(value or ""), flags=re.S | re.I)
    text = " ".join("".join(c if c.isprintable() else " " for c in html.unescape(text)).split())
    return text if len(text) <= limit else text[:limit].rsplit(" ", 1)[0].rstrip(" ,;:.") + "…"


def _day(value):
    value = (value or "").strip()
    try:
        moment = datetime.datetime.fromisoformat(value)
    except ValueError:
        moment = email.utils.parsedate_to_datetime(value)
    return moment.date()


def _link(entry):
    for name, element in entry:
        if name == "link" and element.get("rel", "alternate") == "alternate":
            if url := (element.get("href") or element.text or "").strip():
                return url
    return ""


def parse(data, name, site, usual=None, today=None):
    """The newest posts of an RSS or Atom feed. An entry without a title, a date or an address on its own site is left out."""
    if _DOCTYPE.match(data):
        raise ValueError("Unexpected document type")
    today = today or datetime.date.today()
    posts = {}
    for item in ET.fromstring(data).iter():
        if item.tag.rpartition("}")[2] not in ("item", "entry"):
            continue
        entry = [(child.tag.rpartition("}")[2], child) for child in item]
        said = {}
        for key, element in entry:
            said.setdefault(key, "".join(element.itertext()).strip())
        url, title = _link(entry), _plain(said.get("title"), 300)
        try:
            at = urlsplit(url)
            day = _day(said.get("published") or said.get("pubDate") or said.get("updated") or said.get("date"))
        except (ValueError, TypeError):
            continue
        host = at.hostname or ""
        if at.scheme != "https" or not (host == site or host.endswith("." + site)) or not title or today - day > OLDEST:
            continue
        summary = _plain(said.get("description") or said.get("summary") or said.get("encoded") or said.get("content"), 320)
        found = topics.of(title, summary, usual)
        if found:
            posts.setdefault(url.rstrip("/"), dict(url=url, title=title, source=name, published=day.isoformat(), summary=summary, topics=found))
    return sorted(posts.values(), key=lambda post: post["published"], reverse=True)[:NEWEST]


def _source(source):
    name, site, feeds, usual = source
    posts, failed = {}, 0
    for feed in feeds:
        try:
            for post in parse(_read(feed), name, site, usual):
                posts.setdefault(post["url"].rstrip("/"), post)
        except _FAILURES:
            failed += 1
    return name, list(posts.values()), failed == len(feeds)


def fetch():
    """Ask every blog once, a few at a time. Returns the posts and the names of the blogs that did not answer."""
    with ThreadPoolExecutor(8) as pool:
        answers = list(pool.map(_source, SOURCES))
    return [post for _, posts, _ in answers for post in posts], [name for name, _, failed in answers if failed]
