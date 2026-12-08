from importlib import import_module
from django.apps import apps
from django.contrib.auth import get_user_model
from django.db import connection
from django.test import TestCase
from django.urls import reverse
from accounts.models import Profile, Major
from accounts.discovery import completed_students
from accounts.test_utils import complete_student
from connections.models import Connection
from connections.views import build_suggestions


def student(username, complete=True):
    user = get_user_model().objects.create_user(username, username + '@bc.edu', first_name='Alex', last_name=username)
    profile = Profile.objects.create(user=user, class_year=2027)
    profile.majors.add(Major.objects.get_or_create(name='Computer Science')[0])
    if complete:
        complete_student(user)
    return user


class OnboardingTests(TestCase):
    def setUp(self):
        self.user = student('Reviewer', complete=False)
        self.client.force_login(self.user)

    def test_required_fields_and_optional_photo(self):
        data = {'first_name': 'Alex', 'last_name': 'Baldwin', 'class_year': 2027, 'primary_major': 'Computer Science'}
        for key in data:
            bad = {**data, key: '   ' if key in ['first_name', 'last_name'] else ''}
            response = self.client.post(reverse('accounts:edit'), bad)
            self.assertEqual(response.status_code, 200)
            self.assertFalse(Profile.objects.get(user=self.user).is_complete)
        self.assertRedirects(self.client.post(reverse('accounts:edit'), data), reverse('home'))
        profile = Profile.objects.get(user=self.user)
        self.assertTrue(profile.is_complete)
        self.assertFalse(profile.photo)
        self.assertEqual(profile.primary_major.name, 'Computer Science')
        self.assertContains(self.client.get(reverse('accounts:profile')), 'AB')
        self.assertContains(self.client.get(reverse('accounts:profile')), 'avatar-initials')

    def test_secondary_major_does_not_bypass_primary_selection(self):
        response = self.client.post(reverse('accounts:edit'), {'first_name': 'Alex', 'last_name': 'Baldwin', 'class_year': 2027, 'majors': ['Computer Science']})
        self.assertEqual(response.status_code, 200)
        self.assertFalse(Profile.objects.get(user=self.user).is_complete)

    def test_existing_names_alone_do_not_unlock_app_or_direct_endpoints(self):
        for url in ['/home/', '/connections/', '/messages/', '/events/', '/marketplace/', '/community/', '/hunt/', '/search/']:
            self.assertRedirects(self.client.get(url), reverse('accounts:edit'))
        response = self.client.get('/messages/unread/', HTTP_ACCEPT='application/json')
        self.assertEqual(response.status_code, 403)
        self.assertEqual(response.json()['error'], 'profile_incomplete')
        response = self.client.post('/community/create/', {'name': 'Bypass', 'description': 'Blocked'})
        self.assertEqual(response.status_code, 403)
        from communities.models import Community
        self.assertFalse(Community.objects.filter(name='Bypass').exists())

    def test_existing_complete_profile_becomes_incomplete_if_names_removed(self):
        complete_student(self.user)
        self.assertEqual(self.client.get('/home/').status_code, 200)
        self.user.last_name = ' \t '
        self.user.save(update_fields=['last_name'])
        self.assertRedirects(self.client.get('/home/'), reverse('accounts:edit'))
        self.assertFalse(completed_students().filter(pk=self.user.pk).exists())

    def test_returning_completed_users_land_on_home(self):
        complete_student(self.user)
        self.assertRedirects(self.client.get('/'), reverse('home'))

    def test_valid_edit_keeps_additional_details(self):
        complete_student(self.user)
        response = self.client.post(reverse('accounts:edit'), {'first_name': 'Alex', 'last_name': 'Baldwin', 'class_year': 2028,
            'primary_major': 'Biology', 'majors': ['Computer Science'], 'bio': 'Hello', 'interests': ['Robotics']})
        self.assertRedirects(response, reverse('accounts:profile'))
        profile = Profile.objects.get(user=self.user)
        self.assertSetEqual(set(profile.majors.values_list('name', flat=True)), {'Biology', 'Computer Science'})
        self.assertEqual(profile.bio, 'Hello')

    def test_major_backfill_only_uses_an_unambiguous_existing_major(self):
        one = self.user.profile
        multi = student('Multi', complete=False).profile
        multi.majors.add(Major.objects.create(name='Biology'))
        module = import_module('accounts.migrations.0004_profile_primary_major')
        from types import SimpleNamespace
        module.backfill_primary_major(apps, SimpleNamespace(connection=connection))
        one.refresh_from_db(); multi.refresh_from_db()
        self.assertIsNotNone(one.primary_major_id)
        self.assertIsNone(multi.primary_major_id)

    def test_multiword_names_use_the_same_initials_everywhere(self):
        from accounts.templatetags.profile_tags import initials
        from messaging.views import person
        self.user.last_name = 'Van Baldwin'
        self.user.save(update_fields=['last_name'])
        complete_student(self.user)
        self.assertEqual(initials(self.user), 'AV')
        self.assertEqual(person(self.user)['initials'], 'AV')
        self.assertEqual(self.client.get('/profile/').context['profile']['initials'], 'AV')


class DiscoveryTests(TestCase):
    def setUp(self):
        self.me = student('Viewer')
        self.hidden = student('Hidden', complete=False)
        self.visible = student('Visible')
        self.client.force_login(self.me)

    def test_recommendations_and_global_search_exclude_incomplete_students(self):
        self.assertEqual([s['person'] for s in build_suggestions(self.me)], [self.visible])
        response = self.client.get('/search/', {'q': 'Hidden'})
        self.assertFalse(any(g['key'] == 'students' for g in response.context['groups']))
        self.assertEqual(self.client.get(reverse('accounts:student', args=[self.hidden.pk])).status_code, 404)
        self.assertEqual(self.client.post(reverse('connections:send', args=[self.hidden.pk])).status_code, 404)

    def test_messaging_discovery_excludes_incomplete_connected_student(self):
        Connection.objects.create(from_user=self.me, to_user=self.hidden, status=Connection.Accepted)
        response = self.client.get('/messages/', {'q': 'Hidden'})
        self.assertEqual(response.context['users'], [])
        form = self.client.get(reverse('messaging:group_create')).context['form']
        self.assertNotIn(self.hidden, form.fields['members'].queryset)

    def test_club_invitation_and_community_transfer_discovery(self):
        from clubs.models import Club
        from communities.models import Community, CommunityMembership
        from communities.forms import TransferManagerForm
        club = Club.objects.create(name='Discovery Club', description='Club', manager=self.me)
        response = self.client.get(reverse('clubs:manage', args=[club.slug]), {'q': 'Hidden'})
        self.assertEqual(list(response.context['results']), [])
        community = Community.objects.create(name='Discovery Community', description='Community', manager=self.me)
        CommunityMembership.objects.create(community=community, user=self.hidden)
        self.assertNotIn(self.hidden, TransferManagerForm(community=community).fields['new_manager'].queryset)

    def test_group_management_preserves_selected_incomplete_existing_members(self):
        from messaging.models import Conversation, Membership
        chat = Conversation.objects.create(kind='groups', name='Existing group')
        Membership.objects.create(conversation=chat, user=self.me, admin=True)
        Membership.objects.create(conversation=chat, user=self.hidden)
        response = self.client.post(reverse('messaging:manage', args=[chat.pk]), {'name': 'Updated group', 'members': [self.me.pk, self.hidden.pk], 'admins': [self.me.pk]})
        self.assertEqual(response.status_code, 302)
        self.assertTrue(chat.memberships.filter(user=self.hidden).exists())
