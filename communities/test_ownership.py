from io import StringIO
from django.core.management import call_command
from django.test import TestCase
from django.urls import reverse
from accounts.test_onboarding import student
from .models import Community, CommunityMembership
from clubs.models import Club, ClubMembership, ClubRole


class OwnershipTests(TestCase):
    def setUp(self):
        self.owner = student('Owner')
        self.member = student('Member')
        self.outsider = student('Outsider')
        self.client.force_login(self.owner)

    def group(self, model, **fields):
        with self.captureOnCommitCallbacks(execute=True):
            return model.objects.create(**fields)

    def test_community_creator_is_owner_despite_forged_manager(self):
        response = self.client.post(reverse('communities:create'), {'name': 'Created Community', 'description': 'Community', 'manager': self.outsider.pk})
        community = Community.objects.get(name='Created Community')
        self.assertEqual(community.manager, self.owner)
        self.assertEqual(community.memberships.get(user=self.owner).title, 'Owner')
        self.assertRedirects(response, reverse('communities:detail', args=[community.slug]))
        self.assertContains(self.client.get(reverse('communities:browse')), '>Owner</span>')
        self.assertContains(self.client.get(reverse('communities:detail', args=[community.slug])), '>Owner</span>')
        self.assertContains(self.client.get('/search/', {'q': 'Created Community'}), '>Owner</span>')
        self.assertContains(self.client.get('/profile/'), 'Owner')

    def test_owner_permissions_and_non_owner_cannot_edit_transfer_or_delete(self):
        community = self.group(Community, name='Owned Community', description='Original', manager=self.owner)
        CommunityMembership.objects.create(community=community, user=self.member)
        self.assertEqual(self.client.get(reverse('communities:edit', args=[community.slug])).status_code, 200)
        self.client.force_login(self.outsider)
        for action, data in [('edit', {'name': community.name, 'description': 'Hacked'}), ('transfer', {'new_manager': self.member.pk}), ('delete', {'confirm': 'yes'})]:
            self.client.post(reverse('communities:' + action, args=[community.slug]), data)
            community.refresh_from_db()
            self.assertEqual(community.description, 'Original')
            self.assertEqual(community.manager_id, self.owner.pk)

    def test_transfer_moves_owner_label_and_keeps_both_memberships(self):
        community = self.group(Community, name='Transfer Community', description='Community', manager=self.owner)
        CommunityMembership.objects.create(community=community, user=self.member)
        self.client.post(reverse('communities:transfer', args=[community.slug]), {'new_manager': self.member.pk})
        community.refresh_from_db()
        self.assertEqual(community.manager_id, self.member.pk)
        self.assertEqual(CommunityMembership.objects.get(community=community, user=self.member).title, 'Owner')
        self.assertEqual(CommunityMembership.objects.get(community=community, user=self.owner).title, 'Member')

    def test_club_owner_membership_and_existing_officer_titles(self):
        club = self.group(Club, name='Owned Club', description='Club', manager=self.owner)
        role = ClubRole.objects.create(club=club, name='Treasurer')
        membership = ClubMembership.objects.create(club=club, user=self.member, role=role)
        self.assertEqual(club.memberships.get(user=self.owner).title, 'Owner')
        self.assertEqual(membership.title, 'Treasurer')
        self.assertContains(self.client.get(reverse('clubs:manage', args=[club.slug])), '>Owner</span>')
        self.client.force_login(self.outsider)
        self.assertEqual(self.client.get(reverse('clubs:manage', args=[club.slug])).status_code, 403)
        self.assertEqual(self.client.post(reverse('clubs:edit', args=[club.slug]), {'description': 'Hacked'}).status_code, 403)
        club.refresh_from_db(); self.assertEqual(club.description, 'Club')

    def test_repair_only_uses_recorded_owners_and_is_idempotent(self):
        club = self.group(Club, name='Repair Club', description='Club', manager=self.owner)
        community = self.group(Community, name='Repair Community', description='Community', manager=self.owner)
        unknown = self.group(Community, name='Unassigned Community', description='No reliable owner')
        CommunityMembership.objects.create(community=unknown, user=self.member)
        club.memberships.filter(user=self.owner).delete()
        community.memberships.filter(user=self.owner).delete()
        output = StringIO()
        call_command('audit_ownership', stdout=output)
        self.assertFalse(club.memberships.filter(user=self.owner).exists())
        call_command('audit_ownership', repair=True, stdout=output)
        call_command('audit_ownership', repair=True, stdout=output)
        self.assertEqual(club.memberships.filter(user=self.owner).count(), 1)
        self.assertEqual(community.memberships.filter(user=self.owner).count(), 1)
        unknown.refresh_from_db(); self.assertIsNone(unknown.manager_id)
        self.assertIn('manual review required', output.getvalue())

    def test_owner_cannot_leave_without_transferring_ownership(self):
        community = self.group(Community, name='Cannot Abandon', description='Community', manager=self.owner)
        self.client.post(reverse('communities:leave', args=[community.slug]))
        self.assertTrue(community.memberships.filter(user=self.owner).exists())

    def test_admin_owner_inline_does_not_duplicate_automatic_membership(self):
        from django.contrib.admin.sites import AdminSite
        from django.test import RequestFactory
        from clubs.admin import ClubAdmin
        from communities.admin import CommunityAdmin
        request = RequestFactory().post('/admin/')
        request.user = self.owner
        for model, admin_class, membership, relation in [
            (Club, ClubAdmin, ClubMembership, 'club'),
            (Community, CommunityAdmin, CommunityMembership, 'community'),
        ]:
            with self.captureOnCommitCallbacks(execute=True):
                group = model(name='Admin ' + model.__name__, description='Admin creation')
                admin_class(model, AdminSite()).save_model(request, group, None, False)
                membership.objects.create(**{relation: group, 'user': self.owner})
            self.assertEqual(group.manager_id, self.owner.pk)
            self.assertEqual(membership.objects.filter(**{relation: group, 'user': self.owner}).count(), 1)

    def test_deleted_group_does_not_leave_a_deferred_owner_membership(self):
        with self.captureOnCommitCallbacks(execute=True):
            group = Community.objects.create(name='Deleted before commit', description='Temporary', manager=self.owner)
            group_id = group.pk
            group.delete()
        self.assertFalse(CommunityMembership.objects.filter(community_id=group_id).exists())

    def test_reference_detail_uses_real_counts_and_respects_event_visibility(self):
        from datetime import timedelta
        from django.utils import timezone
        from events.models import Event
        community = self.group(Community, name='Layout community', description='About this community', manager=self.owner)
        Event.objects.create(title='Public upcoming', starts_at=timezone.now() + timedelta(days=2), location='Gasson Hall', description='Public', organizer=self.owner, community=community)
        Event.objects.create(title='Past gathering', starts_at=timezone.now() - timedelta(days=2), location='Gasson Hall', description='Past', organizer=self.owner, community=community)
        Event.objects.create(title='Private upcoming', starts_at=timezone.now() + timedelta(days=3), location='Gasson Hall', description='Private', organizer=self.owner, community=community, members_only=True)
        url = reverse('communities:detail', args=[community.slug])
        response = self.client.get(url)
        self.assertEqual(response.context['member_count'], 1)
        self.assertEqual(response.context['event_count'], 2)
        self.assertContains(response, 'Community info')
        self.assertContains(response, 'Private upcoming')
        self.assertNotContains(response, '<h4>Past gathering</h4>')
        self.client.force_login(self.outsider)
        response = self.client.get(url)
        self.assertEqual(response.context['event_count'], 1)
        self.assertContains(response, 'Public upcoming')
        self.assertNotContains(response, 'Private upcoming')
        self.assertContains(response, 'Join Community')
        self.assertNotContains(response, 'Edit Community')
