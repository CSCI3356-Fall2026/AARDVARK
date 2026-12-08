from accounts.test_utils import complete_student
from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse
from accounts.models import Profile, Major
from .models import Cosmetic, Player


class HuntPageTests(TestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_user('hunt-page-check', 'hunt-page-check@bc.edu')
        profile = Profile.objects.create(user=self.user, class_year=2027)
        profile.majors.add(Major.objects.get_or_create(name='Computer Science')[0])
        complete_student(profile.user)
        self.client.force_login(self.user)

    def test_shop_renders_seeded_items_and_existing_purchase_flow(self):
        player = Player.objects.create(user=self.user, points=1000)
        item = Cosmetic.objects.get(slug='first-steps')
        response = self.client.get(reverse('geocache:shop'))
        self.assertContains(response, item.name)
        self.assertContains(response, reverse('geocache:buy'))
        self.assertRedirects(self.client.post(reverse('geocache:buy'), {'cosmetic_id': item.pk}), reverse('geocache:shop'))
        player.refresh_from_db()
        self.assertEqual(player.points, 1000 - item.price)
        self.assertTrue(self.user.geocache_cosmetics.filter(cosmetic=item).exists())

    def test_leaderboard_renders_ranked_and_empty_weekly_states(self):
        Player.objects.create(user=self.user, lifetime_points=100)
        self.assertContains(self.client.get(reverse('geocache:leaderboard')), '100 points')
        self.assertContains(self.client.get(reverse('geocache:leaderboard'), {'period': 'week'}), 'No catches yet this week.')
