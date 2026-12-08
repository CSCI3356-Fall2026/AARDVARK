from xml.etree import ElementTree

from django.contrib import admin
from django.template.loader import render_to_string
from django.test import SimpleTestCase

from .models import Cosmetic


class RewardsStartupTests(SimpleTestCase):
    def test_cosmetic_admin_prepopulates_slug_from_name(self):
        self.assertEqual(admin.site._registry[Cosmetic].prepopulated_fields, {"slug": ("name",)})

    def test_shared_dock_icons_render_without_merge_artifacts(self):
        for name in ("home", "search", "clubs", "community", "connections", "messages", "events", "marketplace", "news", "hunt", "lostfound", "notifications", "profile"):
            with self.subTest(name=name):
                markup = render_to_string('core/components/app_icon.html', {'name': name})
                self.assertNotIn('<<<<<<<', markup)
                self.assertNotIn('=======', markup)
                self.assertNotIn('>>>>>>>', markup)
                svg = ElementTree.fromstring(markup)
                self.assertEqual(svg.tag, 'svg')
                self.assertGreater(len(svg), 0)
