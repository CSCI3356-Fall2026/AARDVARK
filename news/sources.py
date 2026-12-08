"""The credited news sources the News page pulls from. Students can't post news; add an outlet here instead.

kind:
  rss         - a normal RSS or Atom feed
  bc_news     - BC's official news office, which has no feed, so its homepage is read instead
  gavel       - current publisher homepage article cards (the old WordPress RSS is gone)
  google_news - Google News search results for "Boston College"; each story is credited to its own outlet
topic: force every story from this source into one topic (otherwise it's worked out per story).
"""
from .models import Topic

SOURCES = [
    {
        "key": "bc-news",
        "name": "BC News",
        "kind": "bc_news",
        "url": "https://www.bc.edu/content/bc-web/sites/bc-news.html",
        "homepage": "https://www.bc.edu/bc-web/sites/bc-news.html",
        "about": "Boston College's official news office",
    },
    {
        "key": "the-heights",
        "name": "The Heights",
        "kind": "rss",
        "url": "https://www.bcheights.com/feed/",
        "homepage": "https://www.bcheights.com/",
        "about": "BC's independent student newspaper",
    },
    {
        "key": "the-gavel",
        "name": "The Gavel",
        "kind": "gavel",
        "url": "https://www.thegavelbc.com/",
        "homepage": "https://www.thegavelbc.com/",
        "about": "BC student news magazine",
    },
    {
        "key": "bc-athletics",
        "name": "BC Athletics",
        "kind": "rss",
        "url": "https://bceagles.com/rss",
        "homepage": "https://bceagles.com/",
        "about": "Official site of Boston College Athletics",
        "topic": Topic.SPORTS,
    },
    {
        "key": "bc-interruption",
        "name": "BC Interruption",
        "kind": "rss",
        "url": "https://bcinterruption.com/rss/index.xml",
        "homepage": "https://www.bcinterruption.com/",
        "about": "Boston College sports coverage and analysis",
        "topic": Topic.SPORTS,
    },
    {
        "key": "google-news",
        "name": "Other outlets",
        "kind": "google_news",
        "url": "https://news.google.com/rss/search?q=%22Boston+College%22&hl=en-US&gl=US&ceid=US:en",
        "homepage": "https://news.google.com/search?q=%22Boston%20College%22",
        "about": "Boston College coverage from outlets like The Boston Globe and ESPN, found through Google News",
        # Skip outlets already pulled directly above so the same story doesn't appear twice.
        "skip_domains": ["bcheights.com", "bcgavel.com", "thegavelbc.com", "bceagles.com", "bcinterruption.com", "bc.edu"],
        "limit": 40,
    },
]

SOURCES_BY_KEY = {source["key"]: source for source in SOURCES}
