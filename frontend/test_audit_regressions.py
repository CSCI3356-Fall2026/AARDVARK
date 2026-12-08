from datetime import timedelta
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone
from accounts.test_onboarding import student
from communities.models import Community
from events.models import Event, RSVP
from geocache.models import Player
from geocache.services import leaderboard
from notifications.models import Notification


class AuditRegressionTests(TestCase):
    def setUp(self):
        self.owner, self.member = student('Owner'), student('Member')
        self.client.force_login(self.member)

    def test_exact_community_scope_and_upcoming_count(self):
        first = Community.objects.create(name='CS', description='First', manager=self.owner)
        second = Community.objects.create(name='CS Extra', description='Second', manager=self.owner)
        for title, community, days in [('Upcoming', first, 2), ('Past', first, -2), ('Unrelated', second, 3)]:
            Event.objects.create(title=title, community=community, organizer=self.owner, location='Campus', description=title, starts_at=timezone.now()+timedelta(days=days))
        response = self.client.get(reverse('communities:detail', args=[first.slug]))
        self.assertEqual(response.context['event_count'], 1)
        self.assertContains(response, f'?community={first.pk}')
        response = self.client.get(reverse('events:index'), {'community': first.pk})
        self.assertEqual(list(response.context['events'].values_list('title', flat=True)), ['Upcoming'])
        self.assertContains(response, f'value="{first.pk}"', html=False)

    def test_rsvp_cancellation_removes_notice_and_repeat_rsvp_notifies(self):
        event = Event.objects.create(title='RSVP', organizer=self.owner, location='Campus', description='RSVP', starts_at=timezone.now()+timedelta(days=2))
        self.client.post(reverse('events:rsvp', args=[event.pk]))
        self.assertTrue(Notification.objects.filter(kind='rsvp', event=event).exists())
        self.client.post(reverse('events:cancel_rsvp', args=[event.pk]))
        self.assertFalse(Notification.objects.filter(kind='rsvp', event=event).exists())
        self.client.post(reverse('events:rsvp', args=[event.pk]))
        self.assertEqual(Notification.objects.filter(kind='rsvp', event=event).count(), 1)

    def test_incomplete_students_excluded_from_hunt_leaderboard(self):
        hidden = student('Hidden', complete=False)
        Player.objects.create(user=hidden, points=100, lifetime_points=100)
        Player.objects.create(user=self.member, points=50, lifetime_points=50)
        self.assertEqual([row['user'] for row in leaderboard()], [self.member])

    def test_non_object_and_invalid_hunt_json_are_client_errors(self):
        for body in ('[]', 'null', '42', '"text"', '{invalid'):
            self.assertEqual(self.client.post(reverse('geocache:claim'), data=body, content_type='application/json').status_code, 400)
