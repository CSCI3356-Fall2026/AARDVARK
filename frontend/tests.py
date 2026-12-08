"""Smoke checks for the prototype screens and bc.edu-only Google sign-in."""
from accounts.test_utils import complete_student
from html.parser import HTMLParser
from urllib.parse import urlsplit

from accounts.models import Major, Profile

from django.contrib.staticfiles import finders
from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from .adapters import is_allowed_google_account


SCREENS = [
    ("accounts:edit", "accounts/profile_edit.html"),
    ("accounts:profile", "accounts/profile.html"),
    ("home", "core/home.html"),
    ("clubs:index", "clubs/index.html"),
    ("communities:index", "clubs/community.html"),
    ("connections:index", "connections/index.html"),
    ("messaging:inbox", "direct/inbox.html"),
    ("messaging:club", "direct/inbox.html"),
    ("messaging:marketplace", "direct/inbox.html"),
    ("events:index", "events/index.html"),
    ("events:create", "events/create.html"),
    ("marketplace:index", "marketplace/index.html"),
    ("marketplace:create", "marketplace/create.html"),
    ("news:index", "news/index.html"),
]


class PageReferences(HTMLParser):
    def __init__(self):
        super().__init__()
        self.assets = set()
        self.links = set()

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        source = attrs.get("src") if tag == "img" else attrs.get("href")
        if source and source.startswith("/static/"):
            self.assets.add(urlsplit(source).path.removeprefix("/static/"))
        if tag == "a" and source and source.startswith("/"):
            self.links.add(source)


class PrototypeScreensTests(TestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_user(
            "eagle", "eagle@bc.edu", first_name="Baldwin", last_name="Eagle")
        profile = Profile.objects.create(user=self.user, class_year=2027)
        profile.majors.add(Major.objects.create(name="Computer Science"))
        complete_student(profile.user)
        self.client.force_login(self.user)

    def test_all_screens_render_with_resolvable_assets_and_links(self):
        links = set()
        for name, template in SCREENS:
            with self.subTest(screen=name):
                response = self.client.get(reverse(name))
                self.assertEqual(response.status_code, 200)
                self.assertTemplateUsed(response, template)
                parser = PageReferences()
                parser.feed(response.content.decode())
                self.assertIn("vendor/bootstrap/bootstrap.min.css", parser.assets)
                self.assertIn("core/css/styles.css", parser.assets)
                for asset in parser.assets:
                    self.assertIsNotNone(finders.find(asset), asset)
                links.update(parser.links)
        for link in links:
            with self.subTest(link=link):
                # The landing page sends signed-in students on to home.
                self.assertIn(self.client.get(link).status_code, (200, 302))

    def test_screens_do_not_accept_post_requests(self):
        for name, _ in SCREENS:
            if name in {"marketplace:create", "events:create", "accounts:edit", "accounts:profile"}:
                continue  # Marketplace creation and the existing accounts views accept POST.
            with self.subTest(screen=name):
                self.assertEqual(self.client.post(reverse(name), {}).status_code, 405)

    def test_profile_shows_signed_in_student(self):
        response = self.client.get(reverse("accounts:profile"))
        self.assertContains(response, "Baldwin Eagle")
        self.assertContains(response, "eagle@bc.edu")


class SignInRequiredTests(TestCase):
    def test_landing_is_public_and_links_to_google(self):
        response = self.client.get(reverse("landing"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "/accounts/google/login/")

    def test_app_pages_redirect_signed_out_visitors_to_landing(self):
        for name, _ in SCREENS:
            with self.subTest(screen=name):
                response = self.client.get(reverse(name))
                self.assertRedirects(response, f"{reverse('landing')}?next={reverse(name)}",
                                     fetch_redirect_response=False)


class BCEmailRuleTests(TestCase):
    def claims(self, email, hd="bc.edu", verified=True):
        return {"email": email, "hd": hd, "email_verified": verified}

    def test_verified_bc_edu_account_is_allowed(self):
        self.assertTrue(is_allowed_google_account(self.claims("eagle@bc.edu")))
        self.assertTrue(is_allowed_google_account(self.claims("Eagle@BC.EDU")))

    def test_other_accounts_are_rejected(self):
        for claims in [
            self.claims("someone@gmail.com", hd=None),
            self.claims("eagle@notbc.edu", hd="notbc.edu"),
            self.claims("eagle@bc.edu.evil.com", hd="bc.edu.evil.com"),
            self.claims("eagle@bc.edu", verified=False),
            self.claims("eagle@bc.edu", hd=None),
            {},
        ]:
            with self.subTest(claims=claims):
                self.assertFalse(is_allowed_google_account(claims))


class HomeMapPinTests(TestCase):
    """Pins close together on the campus map merge into one pin showing how many events it holds."""

    def item(self, title, x, y):
        return {"title": title, "href": f"/events/{title}/", "x": x, "y": y}

    def test_far_apart_pins_stay_separate(self):
        from .views import _cluster_pins
        pins = _cluster_pins([self.item("a", 10, 10), self.item("b", 60, 60)])
        self.assertEqual([len(p["events"]) for p in pins], [1, 1])

    def test_close_pins_merge_and_centre_on_their_events(self):
        from .views import _cluster_pins
        pins = _cluster_pins([self.item("a", 40, 50), self.item("b", 42, 50), self.item("c", 90, 10)])
        self.assertEqual(len(pins), 2)
        merged = pins[0]
        self.assertEqual([e["title"] for e in merged["events"]], ["a", "b"])
        self.assertAlmostEqual(merged["x"], 41)
        self.assertAlmostEqual(merged["y"], 50)

    def test_merge_distance_is_the_limit(self):
        from .views import PIN_MERGE_DISTANCE, _cluster_pins
        just_inside = _cluster_pins([self.item("a", 0, 0), self.item("b", PIN_MERGE_DISTANCE - 0.01, 0)])
        just_outside = _cluster_pins([self.item("a", 0, 0), self.item("b", PIN_MERGE_DISTANCE + 0.01, 0)])
        self.assertEqual(len(just_inside), 1)
        self.assertEqual(len(just_outside), 2)

    def test_home_merged_pin_links_to_events_and_list_says_coming_up(self):
        from datetime import timedelta
        from django.utils import timezone
        from events.models import Event

        user = get_user_model().objects.create_user("pins", "pins@bc.edu")
        Profile.objects.create(user=user, class_year=2027).majors.add(Major.objects.create(name="Biology"))
        complete_student(user)
        self.client.force_login(user)
        start = timezone.now() + timedelta(days=2)
        for title, x in (("First", 40), ("Second", 41)):
            Event.objects.create(title=title, starts_at=start, location="Gasson", description="x",
                                 organizer=user, category="social", map_x=x, map_y=50)
        response = self.client.get(reverse("home"))
        self.assertEqual(len(response.context["pins"]), 1)
        self.assertContains(response, 'class="campus-marker is-cluster" href="%s"' % reverse("events:index"))
        self.assertContains(response, 'data-events-url="%s"' % reverse("events:index"))
        self.assertContains(response, "<strong>Coming up</strong>")
