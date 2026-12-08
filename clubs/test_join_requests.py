from django.test import TestCase
from django.urls import reverse
from accounts.test_onboarding import student
from messaging.models import Conversation
from messaging.unified import accessible
from notifications.models import Notification
from .models import Club, ClubJoinRequest, ClubMembership


class JoinRequestTests(TestCase):
    def setUp(self):
        self.owner, self.member, self.other = [student(n) for n in ('Owner', 'Member', 'Other')]
        self.club = Club.objects.create(name='Robotics', description='Club', manager=self.owner)
        self.client.force_login(self.member)

    def request_join(self):
        return self.client.post(reverse('clubs:request_join', args=[self.club.slug]))

    def review(self, decision):
        self.client.force_login(self.owner)
        join = self.club.join_requests.get()
        return self.client.post(reverse('clubs:review_join', args=[self.club.slug, join.pk]), {'decision': decision})

    def test_request_dedup_approval_membership_chat_and_notifications(self):
        self.assertContains(self.client.get(reverse('clubs:detail', args=[self.club.slug])), 'Request to join')
        self.request_join(); self.request_join()
        self.assertEqual(self.club.join_requests.count(), 1)
        self.assertFalse(self.club.memberships.filter(user=self.member).exists())
        self.assertEqual(Notification.objects.filter(recipient=self.owner, key__startswith='club-join-request:').count(), 1)
        chat = Conversation.objects.create(kind='clubs', club=self.club)
        self.assertFalse(accessible(self.member).filter(pk=chat.pk).exists())
        self.review('approve'); self.review('approve')
        self.assertEqual(self.club.memberships.filter(user=self.member).count(), 1)
        self.assertTrue(accessible(self.member).filter(pk=chat.pk).exists())
        self.assertTrue(Notification.objects.filter(recipient=self.member, key__startswith='club-join-result:').exists())

    def test_cancel_decline_and_reapply_preserve_request(self):
        self.request_join(); join = self.club.join_requests.get()
        self.client.post(reverse('clubs:cancel_join', args=[self.club.slug]))
        join.refresh_from_db(); self.assertEqual(join.status, 'canceled')
        self.request_join(); self.review('decline')
        self.assertFalse(self.club.memberships.filter(user=self.member).exists())
        self.client.force_login(self.member); self.request_join()
        join.refresh_from_db(); self.assertEqual(join.status, 'pending')
        self.assertEqual(self.club.join_requests.count(), 1)

    def test_owner_permissions_and_unpublished_club(self):
        self.request_join(); join = self.club.join_requests.get()
        url = reverse('clubs:review_join', args=[self.club.slug, join.pk])
        self.client.force_login(self.other)
        self.assertEqual(self.client.post(url, {'decision': 'approve'}).status_code, 403)
        self.assertFalse(self.club.memberships.filter(user=self.member).exists())
        self.club.status = 'pending'; self.club.save()
        self.assertEqual(self.request_join().status_code, 404)

    def test_direct_owner_add_resolves_pending_request(self):
        self.request_join()
        self.client.force_login(self.owner)
        self.client.post(reverse('clubs:add_member', args=[self.club.slug]), {'user_id': self.member.pk})
        self.assertEqual(self.club.join_requests.get().status, 'approved')

    def test_incomplete_student_cannot_bypass_onboarding(self):
        hidden = student('Hidden', complete=False)
        self.client.force_login(hidden)
        self.assertEqual(self.request_join().status_code, 403)
        self.assertFalse(self.club.join_requests.exists())
