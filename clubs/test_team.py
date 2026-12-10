from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse
from accounts.models import Profile, Major
from accounts.test_utils import complete_student
from connections.models import Connection
from notifications.models import Notification
from .models import Club, ClubMembership, MemberInvitation
from communities.models import Community, CommunityMembership


class TeamManagementTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        major = Major.objects.create(name="Biology")
        for name in ("owner", "admin", "member", "friend", "outsider"):
            user = get_user_model().objects.create_user(name, email=f"{name}@bc.edu")
            Profile.objects.create(user=user, class_year=2027).majors.add(major)
            complete_student(user)
            setattr(cls, name, user)

    def groups(self):
        for model, membership, field, namespace in [(Club, ClubMembership, "club", "clubs"), (Community, CommunityMembership, "community", "communities")]:
            group = model.objects.create(name="Test " + field, manager=self.owner)
            owner, _ = membership.objects.get_or_create(**{field: group}, user=self.owner)
            admin = membership.objects.create(**{field: group}, user=self.admin, is_admin=True)
            member = membership.objects.create(**{field: group}, user=self.member)
            yield group, field, reverse(namespace + ":team", args=[group.slug]), admin, member

    def test_owner_roles_transfer_and_admin_boundaries(self):
        for group, field, url, admin, member in self.groups():
            self.client.force_login(self.outsider)
            self.assertEqual(self.client.get(url).status_code, 403)
            self.client.force_login(self.admin)
            self.assertContains(self.client.get(url), "Invite friends")
            self.assertEqual(self.client.post(url, {"action": "transfer", "membership_id": member.pk, "confirm": "yes"}).status_code, 403)
            self.assertEqual(self.client.post(url, {"action": "promote", "membership_id": member.pk}).status_code, 403)
            self.client.force_login(self.owner)
            self.client.post(url, {"action": "promote", "membership_id": member.pk})
            member.refresh_from_db()
            self.assertTrue(member.is_admin)
            self.client.post(url, {"action": "transfer", "membership_id": member.pk})
            group.refresh_from_db()
            self.assertEqual(group.manager_id, self.owner.pk)
            self.client.post(url, {"action": "transfer", "membership_id": member.pk, "confirm": "yes"})
            group.refresh_from_db()
            self.assertEqual(group.manager_id, self.member.pk)
            self.assertTrue(group.memberships.filter(user=self.owner).exists())

    def test_invites_require_friendship_and_recipient_acceptance(self):
        Connection.objects.create(from_user=self.owner, to_user=self.friend, status=Connection.Accepted)
        for group, field, url, admin, member in self.groups():
            self.client.force_login(self.owner)
            self.assertEqual(self.client.post(url, {"action": "invite", "user_id": self.outsider.pk}).status_code, 404)
            for _ in range(2):
                self.client.post(url, {"action": "invite", "user_id": self.friend.pk})
            invite = MemberInvitation.objects.get(**{field: group}, recipient=self.friend)
            self.assertEqual(Notification.objects.filter(invitation=invite).count(), 1)
            self.assertFalse(group.memberships.filter(user=self.friend).exists())
            endpoint = reverse("clubs:invitation", args=[invite.pk])
            self.assertEqual(self.client.post(endpoint, {"decision": "accept"}).status_code, 404)
            self.client.force_login(self.friend)
            self.client.post(endpoint, {"decision": "accept"})
            self.client.post(endpoint, {"decision": "accept"})
            self.assertEqual(group.memberships.filter(user=self.friend).count(), 1)

    def test_admin_removal_revokes_chat_access_and_canceled_invite_cannot_join(self):
        from messaging.models import Conversation
        from messaging.unified import accessible
        Connection.objects.create(from_user=self.owner, to_user=self.friend, status=Connection.Accepted)
        for group, field, url, admin, member in self.groups():
            chat = Conversation.objects.create(**{field: group}, kind="clubs" if field == "club" else "groups")
            self.client.force_login(self.admin)
            self.client.post(url, {"action": "remove", "membership_id": member.pk})
            self.assertFalse(accessible(self.member).filter(pk=chat.pk).exists())
            owner_member = group.memberships.get(user=self.owner)
            self.assertEqual(self.client.post(url, {"action": "remove", "membership_id": owner_member.pk}).status_code, 403)
            self.client.force_login(self.owner)
            self.client.post(url, {"action": "invite", "user_id": self.friend.pk})
            invite = MemberInvitation.objects.get(**{field: group}, recipient=self.friend)
            self.client.post(url, {"action": "cancel", "invitation_id": invite.pk})
            self.client.force_login(self.friend)
            self.client.post(reverse("clubs:invitation", args=[invite.pk]), {"decision": "accept"})
            self.assertFalse(group.memberships.filter(user=self.friend).exists())
