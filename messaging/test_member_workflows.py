from django.test import TestCase
from django.urls import reverse
from accounts.test_onboarding import student
from communities.models import Community, CommunityMembership
from .models import Conversation, Membership


class MemberWorkflowTests(TestCase):
    def setUp(self):
        self.owner, self.member, self.other = [student(n) for n in ('Admin', 'Member', 'Other')]
        self.chat = Conversation.objects.create(kind='groups', name='Study group')
        Membership.objects.create(conversation=self.chat, user=self.owner, admin=True)
        Membership.objects.create(conversation=self.chat, user=self.member)
        self.client.force_login(self.member)

    def test_read_members_and_confirmed_leave_revoke_access(self):
        self.assertContains(self.client.get(reverse('messaging:members', args=[self.chat.pk])), 'Administrator')
        url = reverse('messaging:leave', args=[self.chat.pk])
        self.client.get(url)
        self.client.post(url, {})
        self.assertTrue(self.chat.memberships.filter(user=self.member).exists())
        self.assertRedirects(self.client.post(url, {'confirm': 'yes'}), reverse('messaging:inbox'))
        self.assertEqual(self.client.get(self.chat.get_absolute_url()).status_code, 404)
        self.assertTrue(Conversation.objects.filter(pk=self.chat.pk).exists())

    def test_last_admin_must_hand_over_and_nonmember_cannot_leave(self):
        self.client.force_login(self.owner)
        url = reverse('messaging:leave', args=[self.chat.pk])
        self.assertContains(self.client.post(url, {'confirm': 'yes'}), 'Assign another administrator')
        self.assertTrue(self.chat.memberships.filter(user=self.owner).exists())
        self.client.force_login(self.other)
        self.assertEqual(self.client.get(url).status_code, 404)
        self.assertEqual(self.client.get(reverse('messaging:members', args=[self.chat.pk])).status_code, 404)

    def test_sole_admin_can_leave_without_destroying_history(self):
        self.chat.memberships.filter(user=self.member).delete()
        self.client.force_login(self.owner)
        self.assertEqual(self.client.post(reverse('messaging:leave', args=[self.chat.pk]), {'confirm':'yes'}).status_code, 302)
        self.assertFalse(self.chat.memberships.exists())
        self.assertTrue(Conversation.objects.filter(pk=self.chat.pk).exists())

    def test_community_owner_can_remove_existing_incomplete_member(self):
        hidden = student('Incomplete', complete=False)
        community = Community.objects.create(name='Community', description='Community', manager=self.owner)
        CommunityMembership.objects.get_or_create(community=community, user=self.owner)
        CommunityMembership.objects.create(community=community, user=hidden)
        self.client.force_login(self.owner)
        edit_url = reverse('communities:edit', args=[community.slug])
        self.assertNotContains(self.client.get(edit_url), '>Delete Community</button>')
        chat, _ = Conversation.objects.get_or_create(kind='groups', community=community)
        manage_url = reverse('messaging:manage', args=[chat.pk])
        self.assertContains(self.client.get(manage_url), 'Incomplete')
        self.client.post(manage_url, {'members': [self.owner.pk]})
        self.assertFalse(community.memberships.filter(user=hidden).exists())
        self.assertContains(self.client.get(edit_url), '>Delete Community</button>')

    def test_group_title_links_to_member_list_and_bad_cursor_is_400(self):
        self.assertContains(self.client.get(self.chat.get_absolute_url()), reverse('messaging:members', args=[self.chat.pk]))
        for value in ('9'*100, '-1', 'not-a-number'):
            self.assertEqual(self.client.get(reverse('messaging:history', args=[self.chat.pk]), {'loaded': value}).status_code, 400)
