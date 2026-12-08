"""Pulls stories from the sources in sources.py and saves new ones as Articles.

Each source is fetched on its own, so one site being down never stops the others.
"""
from concurrent.futures import ThreadPoolExecutor, as_completed
import html
import logging
import re
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta, timezone as dt_timezone
from email.utils import parsedate_to_datetime
from urllib.parse import urljoin, urlsplit

import requests
from django.utils import timezone
from django.db import DatabaseError

from .models import Article, Topic
from .sources import SOURCES

log = logging.getLogger(__name__)

TIMEOUT = (3.05, 6)
HEADERS = {"User-Agent": "Mozilla/5.0 (compatible; BCSocialNews/1.0)"}
# Pages opened per source per refresh to find a missing picture or headline.
PAGE_LOOKUPS_PER_SOURCE = 2

NS = {
    "atom": "http://www.w3.org/2005/Atom",
    "media": "http://search.yahoo.com/mrss/",
    "content": "http://purl.org/rss/1.0/modules/content/",
    "dc": "http://purl.org/dc/elements/1.1/",
}

# ---------------------------------------------------------------- topics

def _words(*words):
    """Whole-word matcher, so "dean" doesn't match "ocean" or "grant" match "immigrant"."""
    return re.compile(r"\b(?:" + "|".join(re.escape(word) for word in words) + r")s?\b")


SPORTS_WORDS = _words(
    "football", "basketball", "hockey", "baseball", "softball", "soccer", "lacrosse", "volleyball", "tennis",
    "swimming", "track and field", "cross country", "golf", "rowing", "sailing", "fencing", "skiing",
    "athletics", "athlete", "student-athlete", "coach", "quarterback", "running back", "ncaa", "acc", "bowl",
    "playoff", "season", "roster", "recruit", "eagles", "game", "pre-game", "postgame", "defeat",
    "tournament", "championship", "scoreboard", "tale of the tape", "report card", "cfp", "fenway", "conte forum",
    "hoop", "rally", "rallies", "victory", "victories", "touchdown", "td", "rushing", "defense", "offense",
    "streak", "knocks off", "pull away", "fall short", "falls short", "overtime", "halftime", "fighting irish",
)
# Outlets that only cover sports: anything they write about BC goes under Sports.
SPORTS_PUBLISHERS = _words(
    "247sports", "on3", "espn", "fox sports", "yahoo sports", "cbs sports", "rivals", "sports illustrated",
    "the athletic", "bc interruption", "eagles maven", "college hockey news", "uscho", "sb nation",
    "field level media", "irish wire", "sports wire",
)
ACADEMIC_WORDS = _words(
    "professor", "faculty", "research", "researcher", "study finds", "study shows", "scholar", "fellowship",
    "grant", "dean", "provost", "school of", "college of", "minor", "curriculum", "institute", "lecture",
    "endowed chair", "chairholder", "phd", "academic", "laboratory", "scientist", "new book", "course",
)
LOCAL_WORDS = _words(
    "boston", "brighton", "newton", "chestnut hill", "brookline", "massachusetts", "mbta", "green line",
    "mayor", "city council", "neighborhood", "metro",
)
# A Google News headline must name BC to be shown.
ABOUT_BC = re.compile(r"\b(?:boston college|bc|eagles|chestnut hill|heights)\b")
CATEGORY_TOPICS = {
    "sports": Topic.SPORTS,
    "metro": Topic.LOCAL,
    "local": Topic.LOCAL,
    "academics": Topic.ACADEMICS,
    "research": Topic.ACADEMICS,
}


def classify(text, categories=(), publisher="", default=Topic.CAMPUS_LIFE):
    """Pick one topic tab for a story: from its feed categories, then who published it, then its words."""
    for category in categories:
        topic = CATEGORY_TOPICS.get(category.strip().lower())
        if topic:
            return topic
    if SPORTS_PUBLISHERS.search(publisher.lower()):
        return Topic.SPORTS
    # "Boston College" would otherwise make every story look like Boston local news.
    words = text.lower().replace("boston college", "bc")
    for pattern, topic in ((SPORTS_WORDS, Topic.SPORTS), (ACADEMIC_WORDS, Topic.ACADEMICS), (LOCAL_WORDS, Topic.LOCAL)):
        if pattern.search(words):
            return topic
    return default


# ---------------------------------------------------------------- helpers

def clean_text(value, limit=None):
    """HTML snippet -> plain text, without WordPress's "The post ... appeared first on ..." footer."""
    text = re.sub(r"<[^>]+>", " ", value or "")
    text = html.unescape(text)
    text = re.sub(r"The post .*? appeared first on .*$", "", text, flags=re.S)
    text = re.sub(r"\s+", " ", text).strip()
    if limit and len(text) > limit:
        text = text[:limit].rsplit(" ", 1)[0].rstrip(".,;:") + "…"
    return text


def parse_date(value):
    if not value:
        return None
    value = value.strip()
    try:
        parsed = parsedate_to_datetime(value)
    except (TypeError, ValueError):
        try:
            parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
        except ValueError:
            return None
    if timezone.is_naive(parsed):
        parsed = timezone.make_aware(parsed, dt_timezone.utc)
    return parsed


def first_image(snippet):
    match = re.search(r"<img[^>]+src=[\"']([^\"']+)", html.unescape(snippet or ""))
    return match.group(1) if match else ""


def get(url):
    response = requests.get(url, headers=HEADERS, timeout=TIMEOUT)
    response.raise_for_status()
    return response


def page_details(url):
    """Headline, description and preview picture that a story's own page shares for link previews."""
    try:
        page = get(url).text
    except requests.RequestException:
        return {}

    def meta(name):
        for pattern in (
            rf'<meta[^>]+(?:property|name)=["\']{name}["\'][^>]*content=["\']([^"\']*)',
            rf'<meta[^>]+content=["\']([^"\']*)["\'][^>]*(?:property|name)=["\']{name}["\']',
        ):
            match = re.search(pattern, page, re.I)
            if match:
                return html.unescape(match.group(1)).strip()
        return ""

    title = re.search(r"<title[^>]*>([^<]*)", page, re.I)
    image = meta("og:image:secure_url") or meta("og:image")
    # BC News bylines end with the month only: "Kathleen Sullivan | University Communications | November 2026".
    byline = re.search(r"\|\s*([A-Z][a-z]+ \d{4})\s*<", page)
    try:
        month = datetime.strptime(byline.group(1), "%B %Y").date() if byline else None
    except ValueError:
        month = None
    return {
        "title": clean_text(title.group(1)) if title else "",
        "description": meta("og:description") or meta("description"),
        "image": urljoin(url, image) if image else "",
        "month": month,
    }


def estimated_date(month, position, now):
    """A date for a story that only says which month it ran, keeping the list's newest-first order.
    This month's stories are spread between the 1st and now; older months sit mid-month."""
    if month is None:
        return now - timedelta(minutes=position)
    local_now = timezone.localtime(now)
    if (month.year, month.month) != (local_now.year, local_now.month):
        return timezone.make_aware(datetime(month.year, month.month, 15, 12))
    month_start = local_now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    step = min((local_now - month_start) / 12, timedelta(days=1))
    return max(now - step * position, month_start)


def _find(element, *paths):
    """First match among paths. (An XML element with no children is falsy, so `a or b` can't be used.)"""
    for path in paths:
        found = element.find(path, NS)
        if found is not None:
            return found
    return None


def _text(element, path):
    found = element.find(path, NS)
    return (found.text or "").strip() if found is not None and found.text else ""


# ---------------------------------------------------------------- readers (each returns a list of story dicts)

def read_feed(source):
    """RSS 2.0 or Atom."""
    root = ET.fromstring(get(source["url"]).content)
    stories = []
    for item in root.iter("item"):
        media = _find(item, "media:content", "media:thumbnail")
        enclosure = item.find("enclosure")
        body = _text(item, "content:encoded") or _text(item, "description")
        image = (media.get("url") if media is not None else "") or (
            enclosure.get("url") if enclosure is not None and "image" in enclosure.get("type", "image") else "")
        stories.append({
            "title": clean_text(_text(item, "title")),
            "url": _text(item, "link"),
            "summary": _text(item, "description"),
            "author": clean_text(_text(item, "dc:creator")),
            "image": image or first_image(body),
            "published": parse_date(_text(item, "pubDate")),
            # BC Athletics packs several into one tag: "Football, Boston College Athletics".
            "categories": [part for c in item.findall("category") if c.text for part in c.text.split(",")],
        })
    for entry in root.iter(f"{{{NS['atom']}}}entry"):
        link = _find(entry, "atom:link[@rel='alternate']", "atom:link")
        body = _text(entry, "atom:content") or _text(entry, "atom:summary")
        stories.append({
            "title": clean_text(_text(entry, "atom:title")),
            "url": link.get("href", "") if link is not None else "",
            "summary": _text(entry, "atom:summary") or body,
            "author": clean_text(_text(entry, "atom:author/atom:name")),
            "image": first_image(body),
            "published": parse_date(_text(entry, "atom:published") or _text(entry, "atom:updated")),
            "categories": [c.get("term", "") for c in entry.findall("atom:category", NS)],
        })
    return stories


def read_google_news(source):
    """Google News search results. Each story is credited to the outlet that wrote it."""
    root = ET.fromstring(get(source["url"]).content)
    skip = tuple(source.get("skip_domains", ()))
    stories = []
    for item in root.iter("item"):
        outlet = item.find("source")
        publisher = (outlet.text or "").strip() if outlet is not None else ""
        outlet_domain = urlsplit(outlet.get("url", "")).netloc.lower() if outlet is not None else ""
        if not publisher or outlet_domain.endswith(skip):
            continue
        title = clean_text(_text(item, "title"))
        if title.endswith(f" - {publisher}"):
            title = title[: -len(publisher) - 3]
        if not ABOUT_BC.search(title.lower()):
            continue  # Search hits that only mention BC in passing (e.g. league-wide rankings).
        stories.append({
            "title": title,
            "url": _text(item, "link"),
            "publisher": publisher,
            "published": parse_date(_text(item, "pubDate")),
        })
    stories.sort(key=lambda story: story["published"] or timezone.now(), reverse=True)
    return stories[: source.get("limit", 40)]


def read_bc_news(source):
    """BC News has no feed, so read the story list off its homepage, newest first."""
    page = get(source["url"]).text
    stories, seen = [], set()
    for block in page.split('class="article-block')[1:]:
        link = re.search(r'href="([^"]*/bc-news/articles/[^"]+\.html)"', block)
        if not link:
            continue
        url = urljoin("https://www.bc.edu", link.group(1).replace("/content/bc-web/", "/bc-web/"))
        if url in seen:
            continue
        seen.add(url)
        image = re.search(r'<img[^>]+src="([^"]+)"', block)
        headline = re.search(r"<h3[^>]*>(.*?)</h3>", block, re.S)
        blurb = re.search(r"</h3>\s*<div>(.*?)</div>", block, re.S)
        stories.append({
            "title": clean_text(headline.group(1)) if headline else "",
            "url": url,
            "summary": blurb.group(1) if blurb else "",
            "image": urljoin("https://www.bc.edu", image.group(1)) if image else "",
            "published": None,  # The homepage shows no dates; first-seen time is used instead.
            "needs_page": True,  # Homepage headlines are short ("New minors"); the story page has the real one.
        })
    return stories


def read_gavel(source):
    """The publisher moved from WordPress RSS to server-rendered article cards."""
    page = get(source["url"]).text
    stories, seen = [], set()
    for match in re.finditer(r'<a\b[^>]*href=["\'](/articles/[^"\']+)["\'][^>]*>(.*?)</a>', page, re.S | re.I):
        url = urljoin(source["url"], html.unescape(match.group(1)))
        if url in seen:
            continue
        block = match.group(2)
        title = re.search(r'<h[23]\b[^>]*>(.*?)</h[23]>', block, re.S | re.I)
        if not title:
            continue
        seen.add(url)
        date = re.search(r'<time\b[^>]*datetime=["\']([^"\']+)', block, re.I)
        image = first_image(block)
        stories.append({"title": clean_text(title.group(1)), "url": url,
                        "image": urljoin(source["url"], image) if image else "",
                        "published": parse_date(date.group(1)) if date else None})
    if not stories:
        raise ValueError("The Gavel returned no recognizable article cards")
    return stories[:24]


READERS = {"rss": read_feed, "google_news": read_google_news, "bc_news": read_bc_news, "gavel": read_gavel}


# ---------------------------------------------------------------- saving

def save_stories(source, stories):
    """Save stories not already stored. Returns how many were added."""
    stories = [story for story in stories if story.get("url") and (story.get("title") or story.get("needs_page"))]
    known = set(Article.objects.filter(url__in=[story["url"] for story in stories]).values_list("url", flat=True))
    now = timezone.now()
    lookups = 0
    added = []
    for position, story in enumerate(stories):
        if story["url"] in known:
            continue
        if (story.get("needs_page") or not story.get("image")) and source["kind"] != "google_news" \
                and lookups < PAGE_LOOKUPS_PER_SOURCE:
            lookups += 1
            details = page_details(story["url"])
            if story.get("needs_page") and details.get("title"):
                story["title"] = details["title"]
                story["summary"] = details.get("description") or story.get("summary", "")
            story["image"] = story.get("image") or details.get("image", "")
            story["month"] = details.get("month")
        if not story.get("title"):
            continue
        summary = clean_text(story.get("summary", ""), limit=280)
        topic = source.get("topic") or classify(
            f"{story['title']} {summary}", story.get("categories", ()), story.get("publisher", ""))
        if source["kind"] == "google_news" and topic == Topic.CAMPUS_LIFE:
            topic = Topic.LOCAL  # Outside coverage that isn't sports or academics reads as news about BC from Boston outlets.
        added.append(Article(
            source=source["key"],
            publisher=story.get("publisher") or source["name"],
            title=story["title"][:300],
            url=story["url"],
            summary=summary,
            author=story.get("author", "")[:200],
            image_url=story.get("image", "")[:1000],
            topic=topic,
            published_at=story.get("published") or estimated_date(story.get("month"), position, now),
        ))
    Article.objects.bulk_create(added, ignore_conflicts=True)
    return len(added)


def refresh(sources=SOURCES):
    """Fetch every source. Returns {source key: number added, or the error message}."""
    results = {}
    # Only network reading is concurrent; database writes stay on this thread.
    with ThreadPoolExecutor(max_workers=3) as pool:
        pending = {pool.submit(READERS[source["kind"]], source): source for source in sources}
        for future in as_completed(pending):
            source = pending[future]
            try:
                results[source["key"]] = save_stories(source, future.result())
            except (requests.RequestException, ET.ParseError, ValueError, DatabaseError) as error:
                log.warning("News source %s failed: %s", source["key"], error)
                results[source["key"]] = f"failed: {error}"
    return results
