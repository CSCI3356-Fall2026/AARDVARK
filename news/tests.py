"""News tests. No test touches the internet: every download is replaced with a canned page."""
from accounts.test_utils import complete_student
from datetime import date, datetime, timedelta
from unittest import mock

from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.template import response
from django.test import SimpleTestCase, TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from accounts.models import Major, Profile

from . import feeds, refresh
from .models import Article, Topic
from .sources import SOURCES_BY_KEY

RSS = b"""<?xml version="1.0" encoding="UTF-8"?>
<rss version="2.0" xmlns:dc="http://purl.org/dc/elements/1.1/" xmlns:media="http://search.yahoo.com/mrss/">
<channel>
  <item>
    <title>Eagles Beat Notre Dame &amp; Clinch Bowl Bid</title>
    <link>https://www.bcheights.com/1/sports/eagles-beat-notre-dame/</link>
    <dc:creator><![CDATA[ Jane Doe ]]></dc:creator>
    <pubDate>Mon, 16 Nov 2026 03:15:07 +0000</pubDate>
    <category><![CDATA[Sports]]></category>
    <description><![CDATA[<p>A big win in South Bend.</p><p>The post <a href="x">Eagles</a> appeared first on <a href="y">The Heights</a>.</p>]]></description>
    <media:thumbnail url="https://img.example/eagles.jpg" />
  </item>
  <item>
    <title>Dining Hall Adds Late Night Hours</title>
    <link>https://www.bcheights.com/2/news/dining/</link>
    <pubDate>Sun, 15 Nov 2026 12:00:00 +0000</pubDate>
    <category><![CDATA[News]]></category>
    <description><![CDATA[Students can now eat until 2 a.m.]]></description>
  </item>
</channel>
</rss>"""

ATOM = b"""<?xml version="1.0" encoding="UTF-8"?>
<feed xmlns="http://www.w3.org/2005/Atom">
  <entry>
    <author><name>Sam Writer</name></author>
    <title type="html"><![CDATA[BC Overcomes Poor Shooting]]></title>
    <link rel="alternate" type="text/html" href="https://www.bcinterruption.com/bc-hoops/1" />
    <published>2026-11-15T15:25:06-05:00</published>
    <summary type="html"><![CDATA[BC beat UNH 67-55.]]></summary>
    <content type="html"><![CDATA[<p><img src="https://img.example/hoops.jpg"> Game story.</p>]]></content>
  </entry>
</feed>"""

GOOGLE = b"""<?xml version="1.0" encoding="UTF-8"?>
<rss version="2.0"><channel>
  <item><title>Boston College names new dean - The Boston Globe</title><link>https://news.google.com/a</link>
    <pubDate>Sun, 15 Nov 2026 21:44:12 GMT</pubDate><source url="https://www.bostonglobe.com">The Boston Globe</source></item>
  <item><title>Top 25 college football rankings - ESPN</title><link>https://news.google.com/b</link>
    <pubDate>Sun, 15 Nov 2026 20:00:00 GMT</pubDate><source url="https://www.espn.com">ESPN</source></item>
  <item><title>BC endowment grows - The Heights</title><link>https://news.google.com/c</link>
    <pubDate>Sun, 15 Nov 2026 19:00:00 GMT</pubDate><source url="https://www.bcheights.com">The Heights</source></item>
</channel></rss>"""

BC_NEWS_HOME = """
<div class="article-block normal-width">
  <a href="/content/bc-web/sites/bc-news/articles/2026/fall/new-minors.html" class="article-image">
    <div class="image"><img src="/content/dam/minors.webp" alt=""/></div></a>
  <div class="content"><a href="/content/bc-web/sites/bc-news/articles/2026/fall/new-minors.html" class="article">
    <h3 class="short-headline">New minors</h3>
    <div>They explore theological connections.</div></a></div>
</div>
<div class="article-block normal-width">
  <a href="/content/bc-web/sites/bc-news/articles/2026/fall/new-minors.html" class="article-image"></a>
</div>
"""

STORY_PAGE = """<html><head><title>Theology Department Launches Three New Minors</title>
<meta property="og:description" content="Three new minors place theology in conversation with the economy."/>
<meta property="og:image" content="https://bc.edu/minors-banner.jpg"/></head>
<body><p>Kathleen Sullivan | University Communications | October 2026</p></body></html>"""


def fake_get(pages):
    """Stands in for feeds.get: returns the canned page for each URL."""
    def get(url):
        body = pages[url]
        return mock.Mock(content=body if isinstance(body, bytes) else body.encode(),
                         text=body.decode() if isinstance(body, bytes) else body)
    return get


def make_article(**fields):
    defaults = {
        "source": "the-heights", "publisher": "The Heights", "title": "A story",
        "url": f"https://example.com/{Article.objects.count()}", "topic": Topic.CAMPUS_LIFE,
        "published_at": timezone.now(),
    }
    return Article.objects.create(**{**defaults, **fields})


class ClassifyTests(SimpleTestCase):
    def test_feed_category_wins(self):
        self.assertEqual(feeds.classify("Anything at all", ["Sports"]), Topic.SPORTS)
        self.assertEqual(feeds.classify("Anything at all", ["Metro"]), Topic.LOCAL)

    def test_words(self):
        self.assertEqual(feeds.classify("Eagles hockey sweeps BU"), Topic.SPORTS)
        self.assertEqual(feeds.classify("Professor wins NSF grant for ocean research"), Topic.ACADEMICS)
        self.assertEqual(feeds.classify("Green Line closures this weekend"), Topic.LOCAL)
        self.assertEqual(feeds.classify("Your guide to a budget Friendsgiving"), Topic.CAMPUS_LIFE)

    def test_boston_college_alone_is_not_local_news(self):
        self.assertEqual(feeds.classify("Boston College opens new student center"), Topic.CAMPUS_LIFE)

    def test_whole_words_only(self):
        # "dean" is inside "ocean", "grant" inside "immigrant": neither should count as academics.
        self.assertEqual(feeds.classify("Ocean views and an immigrant story"), Topic.CAMPUS_LIFE)

    def test_sports_outlets(self):
        self.assertEqual(feeds.classify("Tale of the tape: BC", publisher="247Sports"), Topic.SPORTS)


class HelperTests(SimpleTestCase):
    def test_clean_text_strips_html_and_wordpress_footer(self):
        text = feeds.clean_text('<p>Hello &amp; welcome.</p><p>The post <a>X</a> appeared first on <a>Y</a>.</p>')
        self.assertEqual(text, "Hello & welcome.")

    def test_clean_text_limit(self):
        self.assertEqual(feeds.clean_text("one two three four", limit=10), "one two…")

    def test_parse_date(self):
        self.assertEqual(feeds.parse_date("Mon, 16 Nov 2026 03:15:07 +0000").hour, 3)
        self.assertIsNotNone(feeds.parse_date("2026-11-15T15:25:06-05:00"))
        self.assertIsNone(feeds.parse_date("not a date"))

    def test_estimated_date_keeps_order_inside_this_month(self):
        now = timezone.make_aware(datetime(2026, 11, 16, 12))
        first, second = (feeds.estimated_date(date(2026, 11, 1), i, now) for i in (0, 1))
        self.assertEqual(first, now)
        self.assertLess(second, first)
        self.assertGreaterEqual(feeds.estimated_date(date(2026, 11, 1), 50, now).day, 1)

    def test_estimated_date_older_month_is_mid_month(self):
        now = timezone.make_aware(datetime(2026, 11, 16, 12))
        self.assertEqual(timezone.localtime(feeds.estimated_date(date(2026, 10, 1), 3, now)).day, 15)


class ReaderTests(SimpleTestCase):
    def test_rss(self):
        source = SOURCES_BY_KEY["the-heights"]
        with mock.patch.object(feeds, "get", fake_get({source["url"]: RSS})):
            first, second = feeds.read_feed(source)
        self.assertEqual(first["title"], "Eagles Beat Notre Dame & Clinch Bowl Bid")
        self.assertEqual(first["author"], "Jane Doe")
        self.assertEqual(first["image"], "https://img.example/eagles.jpg")
        self.assertIn("Sports", first["categories"])
        self.assertEqual(second["image"], "")

    def test_atom(self):
        source = SOURCES_BY_KEY["bc-interruption"]
        with mock.patch.object(feeds, "get", fake_get({source["url"]: ATOM})):
            [story] = feeds.read_feed(source)
        self.assertEqual(story["url"], "https://www.bcinterruption.com/bc-hoops/1")
        self.assertEqual(story["image"], "https://img.example/hoops.jpg")
        self.assertEqual(story["author"], "Sam Writer")

    def test_google_news_credits_outlet_and_skips_duplicates_and_off_topic(self):
        source = SOURCES_BY_KEY["google-news"]
        with mock.patch.object(feeds, "get", fake_get({source["url"]: GOOGLE})):
            stories = feeds.read_google_news(source)
        # ESPN's league-wide rankings don't name BC; The Heights is already pulled directly.
        self.assertEqual([(s["publisher"], s["title"]) for s in stories],
                         [("The Boston Globe", "Boston College names new dean")])

    def test_bc_news_homepage(self):
        source = SOURCES_BY_KEY["bc-news"]
        with mock.patch.object(feeds, "get", fake_get({source["url"]: BC_NEWS_HOME})):
            [story] = feeds.read_bc_news(source)
        self.assertEqual(story["url"], "https://www.bc.edu/bc-web/sites/bc-news/articles/2026/fall/new-minors.html")
        self.assertEqual(story["image"], "https://www.bc.edu/content/dam/minors.webp")
        self.assertTrue(story["needs_page"])


class SaveTests(TestCase):
    def test_saves_new_stories_once_with_topics(self):
        source = SOURCES_BY_KEY["the-heights"]
        pages = {source["url"]: RSS, "https://www.bcheights.com/2/news/dining/": STORY_PAGE}
        with mock.patch.object(feeds, "get", fake_get(pages)):
            self.assertEqual(feeds.refresh([source]), {"the-heights": 2})
            self.assertEqual(feeds.refresh([source]), {"the-heights": 0})
        sports = Article.objects.get(topic=Topic.SPORTS)
        self.assertEqual(sports.publisher, "The Heights")
        self.assertEqual(sports.summary, "A big win in South Bend.")
        # The second story had no picture in the feed, so its page's preview picture is used.
        self.assertEqual(Article.objects.get(topic=Topic.CAMPUS_LIFE).image_url, "https://bc.edu/minors-banner.jpg")

    def test_bc_news_uses_story_page_headline_and_month(self):
        source = SOURCES_BY_KEY["bc-news"]
        story_url = "https://www.bc.edu/bc-web/sites/bc-news/articles/2026/fall/new-minors.html"
        with mock.patch.object(feeds, "get", fake_get({source["url"]: BC_NEWS_HOME, story_url: STORY_PAGE})):
            feeds.refresh([source])
        article = Article.objects.get()
        self.assertEqual(article.title, "Theology Department Launches Three New Minors")
        self.assertEqual(article.publisher, "BC News")
        self.assertEqual(timezone.localtime(article.published_at).month, 10)

    def test_one_broken_source_does_not_stop_the_others(self):
        good, broken = SOURCES_BY_KEY["the-heights"], SOURCES_BY_KEY["the-gavel"]

        def get(url):
            if url == broken["url"]:
                raise feeds.requests.ConnectionError("down")
            return fake_get({good["url"]: RSS})(url)

        with mock.patch.object(feeds, "get", get), mock.patch.object(feeds, "page_details", return_value={}):
            results = feeds.refresh([broken, good])
        self.assertTrue(results["the-gavel"].startswith("failed"))
        self.assertEqual(results["the-heights"], 2)


class AgeTests(SimpleTestCase):
    def test_labels(self):
        now = timezone.now()
        for delta, label in [(timedelta(seconds=10), "just now"), (timedelta(minutes=5), "5m ago"),
                             (timedelta(hours=3), "3h ago"), (timedelta(days=2), "2d ago")]:
            self.assertEqual(Article(published_at=now - delta).age, label)
        self.assertNotIn("ago", Article(published_at=now - timedelta(days=30)).age)


class NewsPageTests(TestCase):
    def setUp(self):
        user = get_user_model().objects.create_user("eagle", "eagle@bc.edu")
        profile = Profile.objects.create(user=user, class_year=2027)
        profile.majors.add(Major.objects.create(name="Computer Science"))
        complete_student(profile.user)
        self.client.force_login(user)
        now = timezone.now()
        self.game = make_article(source="bc-athletics", publisher="BC Athletics", title="Hockey sweeps BU",
                                 topic=Topic.SPORTS, published_at=now)
        self.lecture = make_article(source="bc-news", publisher="BC News", title="Professor gives lecture",
                                    summary="On ocean science.", topic=Topic.ACADEMICS, published_at=now - timedelta(hours=1))
        self.dining = make_article(title="Dining hall hours", published_at=now - timedelta(hours=2))

    def titles(self, **params):
        response = self.client.get(reverse("news:index"), params)
        self.assertEqual(response.status_code, 200)
        return [a.title for a in response.context["articles"]]

    def test_newest_first(self):
        self.assertEqual(self.titles(), ["Hockey sweeps BU", "Professor gives lecture", "Dining hall hours"])

    def test_topic_source_and_search_filters(self):
        self.assertEqual(self.titles(topic="sports"), ["Hockey sweeps BU"])
        self.assertEqual(self.titles(source="bc-news"), ["Professor gives lecture"])
        self.assertEqual(self.titles(q="ocean"), ["Professor gives lecture"])
        self.assertEqual(self.titles(q="heights"), ["Dining hall hours"])  # matches the outlet name
        self.assertEqual(self.titles(q="hockey", topic="academics"), [])

    def test_unknown_filters_are_ignored(self):
        self.assertEqual(len(self.titles(topic="gossip", source="tabloid")), 3)

    def test_cards_credit_outlet_and_open_original_in_new_tab(self):
        response = self.client.get(reverse("news:index"))
        self.assertContains(response, f'href="{self.game.url}" target="_blank" rel="noopener noreferrer"')
        self.assertContains(response, "<strong>BC Athletics</strong>")

    def test_other_source_chips_stay_after_picking_one(self):
        response = self.client.get(reverse("news:index"), {"source": "bc-news"})
        chips = {chip["label"]: chip for chip in response.context["source_chips"]}
        self.assertEqual(set(chips), {"All sources", "BC News", "BC Athletics", "The Heights"})
        self.assertTrue(chips["BC News"]["active"])
        self.assertEqual(chips["BC Athletics"]["count"], 1)
        self.assertEqual(chips["BC Athletics"]["url"], "?source=bc-athletics")

    def test_tabs_keep_search(self):
        response = self.client.get(reverse("news:index"), {"q": "hall"})
        sports_tab = next(tab for tab in response.context["topic_tabs"] if tab["label"] == "Sports")
        self.assertEqual(sports_tab["url"], "?q=hall&topic=sports")

    def test_pagination(self):
        for i in range(20):
            make_article(title=f"Extra {i}", published_at=timezone.now() - timedelta(days=1, minutes=i))
        response = self.client.get(reverse("news:index"))
        self.assertEqual(len(response.context["articles"]), 18)
        self.assertEqual(response.context["next_url"], "?page=2")
        self.assertEqual(len(self.client.get(reverse("news:index"), {"page": 2}).context["articles"]), 5)

    def test_empty_states(self):
        self.assertContains(self.client.get(reverse("news:index"), {"q": "zzz"}), "No stories match")
        Article.objects.all().delete()
        self.assertContains(self.client.get(reverse("news:index")), "Getting the latest stories")

    def test_requires_sign_in(self):
        self.client.logout()
        self.assertEqual(self.client.get(reverse("news:index")).status_code, 302)

    def test_site_search_finds_real_news(self):
        response = self.client.get(reverse("search"), {"q": "hockey"})
        news = {group["label"]: group["items"] for group in response.context["groups"]}["News"]
        self.assertEqual(news[0]["href"], self.game.url)

class AutoRefreshTests(TestCase):
    def setUp(self):
        cache.clear()
        # Run worker logic inline without closing TestCase's transaction connection.
        cleanup = mock.patch.object(refresh.connections, 'close_all')
        self.worker_cleanup = cleanup.start()
        self.addCleanup(cleanup.stop)

    @override_settings(NEWS_AUTO_REFRESH=True)
    def test_starts_once_then_waits(self):
        with mock.patch.object(refresh.threading, "Thread") as thread:
            self.assertTrue(refresh.refresh_if_stale())
            self.assertFalse(refresh.refresh_if_stale())  # already running
        self.assertEqual(thread.call_count, 1)
        with mock.patch.object(refresh, "refresh", return_value={"the-heights": 0}):
            refresh._run()
        with mock.patch.object(refresh.threading, "Thread") as thread:
            self.assertFalse(refresh.refresh_if_stale())  # just refreshed
        thread.assert_not_called()

    @override_settings(NEWS_AUTO_REFRESH=False)
    def test_off_in_tests(self):
        with mock.patch.object(refresh.threading, "Thread") as thread:
            self.assertFalse(refresh.refresh_if_stale())
        thread.assert_not_called()


class NewsReliabilityTests(TestCase):
    def setUp(self):
        cache.clear()
        # Run worker logic inline without closing TestCase's transaction connection.
        cleanup = mock.patch.object(refresh.connections, 'close_all')
        self.worker_cleanup = cleanup.start()
        self.addCleanup(cleanup.stop)

    def test_current_gavel_article_cards_are_real_and_deduplicated(self):
        page = '''<a href="/articles/campus-report"><h2>Campus &amp; student report</h2>
        <img src="/images/report.jpg"><time datetime="2026-12-07T10:00:00Z"></time></a>
        <a href="/articles/campus-report"><h3>Duplicate</h3></a>'''
        with mock.patch.object(feeds, 'get', return_value=mock.Mock(text=page)):
            result = feeds.read_gavel(SOURCES_BY_KEY['the-gavel'])
        self.assertEqual(len(result), 1)
        self.assertEqual(result[0]['title'], 'Campus & student report')
        self.assertEqual(result[0]['url'], 'https://www.thegavelbc.com/articles/campus-report')
        self.assertIsNotNone(result[0]['published'])

    def test_malformed_source_does_not_replace_cached_stories_or_block_good_source(self):
        existing = make_article(title='Cached story')
        broken, good = SOURCES_BY_KEY['bc-athletics'], SOURCES_BY_KEY['the-heights']
        def get(url):
            return mock.Mock(content=b'not XML' if url == broken['url'] else RSS)
        with mock.patch.object(feeds, 'get', get), mock.patch.object(feeds, 'page_details', return_value={}):
            result = feeds.refresh([broken, good])
        self.assertTrue(result['bc-athletics'].startswith('failed'))
        self.assertEqual(result['the-heights'], 2)
        self.assertTrue(Article.objects.filter(pk=existing.pk).exists())

    def test_all_failed_sources_retry_soon_and_are_not_marked_successful(self):
        with mock.patch.object(refresh, 'refresh', return_value={'the-heights': 'failed: timeout'}):
            refresh._run()
        self.assertIsNone(cache.get(refresh.LAST_REFRESH_KEY))
        self.assertIsNotNone(cache.get(refresh.RETRY_KEY))
        with override_settings(NEWS_AUTO_REFRESH=True), mock.patch.object(refresh.threading, 'Thread') as thread:
            self.assertFalse(refresh.refresh_if_stale())
            thread.assert_not_called()
        cache.delete(refresh.RETRY_KEY)
        with override_settings(NEWS_AUTO_REFRESH=True), mock.patch.object(refresh.threading, 'Thread') as thread:
            self.assertTrue(refresh.refresh_if_stale())
            thread.assert_called_once()

    def test_partial_success_even_with_zero_new_stories_updates_success_time(self):
        with mock.patch.object(refresh, 'refresh', return_value={'the-heights': 0, 'the-gavel': 'failed: timeout'}):
            refresh._run()
        self.assertIsNotNone(cache.get(refresh.LAST_REFRESH_KEY))
        self.assertIsNone(cache.get(refresh.RETRY_KEY))
        self.assertFalse(refresh.is_refreshing())

    def test_failed_background_refresh_releases_lock(self):
        cache.set(refresh.LOCK_KEY, True)
        with mock.patch.object(refresh, 'refresh', side_effect=RuntimeError('offline')):
            refresh._run()
        self.assertFalse(refresh.is_refreshing())
        self.assertIsNone(cache.get(refresh.LAST_REFRESH_KEY))
        self.worker_cleanup.assert_called_once()

    def test_request_timeouts_are_bounded(self):
        response = mock.Mock()
        with mock.patch.object(feeds.requests, 'get', return_value=response) as get:
            feeds.get('https://example.com/feed')
        self.assertEqual(get.call_args.kwargs['timeout'], (3.05, 6))
        response.raise_for_status.assert_called_once()

    def test_bad_source_record_does_not_prevent_other_source_saving(self):
        from django.db import DataError
        first, second = SOURCES_BY_KEY['the-heights'], SOURCES_BY_KEY['bc-athletics']
        def save(source, stories):
            if source['key'] == first['key']:
                raise DataError('Malformed source data')
            return 1
        with mock.patch.dict(feeds.READERS, {'rss': lambda source: []}), mock.patch.object(feeds, 'save_stories', side_effect=save):
            result = feeds.refresh([first, second])
        self.assertTrue(result[first['key']].startswith('failed'))
        self.assertEqual(result[second['key']], 1)

    def test_empty_failed_refresh_is_explained_without_breaking_the_page(self):
        from accounts.test_onboarding import student
        self.client.force_login(student('NewsViewer'))
        cache.set(refresh.RETRY_KEY, timezone.now() + timedelta(minutes=1), timeout=60)
        response = self.client.get(reverse('news:index'))
        self.assertContains(response, 'News sources are temporarily unavailable.')
