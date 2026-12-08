from accounts.test_utils import complete_student
from connections.models import Connection
from uuid import uuid4
from django.test import TestCase
from django.contrib.auth import get_user_model
from django.urls import reverse
from accounts.models import Profile, Major
from clubs.models import Club, ClubMembership
from communities.models import Community, CommunityMembership
from marketplace.models import Listing, MarketplaceConversation, MarketplaceMessage
from .models import Conversation, Message, Membership, Reaction
from . import services, unified

class UnifiedTests(TestCase):
    def setUp(self):
        self.a=get_user_model().objects.create_user('a','a@bc.edu')
        self.b=get_user_model().objects.create_user('b','b@bc.edu')
        self.c=get_user_model().objects.create_user('c','c@bc.edu')
        major=Major.objects.create(name='Computer Science')
        for user in [self.a,self.b,self.c]:
            p=Profile.objects.create(user=user,class_year=2027);p.majors.add(major)
            complete_student(p.user)
        Connection.objects.get_or_create(from_user=self.a,to_user=self.b,defaults={"status":Connection.Accepted})
        Connection.objects.get_or_create(from_user=self.a,to_user=self.c,defaults={"status":Connection.Accepted})
        self.client.force_login(self.a)
        self.chat=services.start_conversation(self.a,self.b)
        self.message=services.send_message(self.chat,self.a,'hello',uuid4())

    def action(self,op,emoji='👍'):
        return self.client.post(reverse('messaging:action',args=[self.chat.pk,self.message.pk]),{'action':op,'emoji':emoji})

    def test_delete_permissions_and_persistence(self):
        self.client.force_login(self.b)
        self.assertEqual(self.action('delete').status_code,403)
        self.assertEqual(self.action('hide').status_code,200)
        self.assertFalse(unified.visible(self.chat,self.b).exists())
        self.assertTrue(unified.visible(self.chat,self.a).exists())
        self.client.force_login(self.a);self.action('delete');self.message.refresh_from_db()
        self.assertTrue(self.message.deleted);self.assertEqual(self.message.body,'')
        history=self.client.get(reverse('messaging:history',args=[self.chat.pk]),{'loaded':self.message.pk}).json()
        self.assertEqual(history['changed'][0]['body'],'This message was deleted')
        self.assertContains(self.client.get(self.chat.get_absolute_url()),'This message was deleted')

    def test_reactions_change_toggle_and_counts(self):
        self.action('react');self.client.force_login(self.b);self.action('react')
        self.assertEqual(Reaction.objects.count(),2)
        payload=self.client.get(reverse('messaging:history',args=[self.chat.pk])).json()['messages'][0]
        self.assertEqual(payload['reactions'][0]['count'],2)
        self.action('react','❤️');self.assertEqual(Reaction.objects.get(user=self.b).emoji,'❤️')
        self.action('react','❤️');self.assertFalse(Reaction.objects.filter(user=self.b).exists())
        self.client.force_login(self.c);self.assertEqual(self.action('react').status_code,404)

    def test_club_and_community_membership_revocation(self):
        club=Club.objects.create(name='Club',description='Club',manager=self.a)
        member=ClubMembership.objects.create(club=club,user=self.b)
        community=Community.objects.create(name='Community',description='Community',manager=self.a)
        CommunityMembership.objects.create(community=community,user=self.b)
        unified.sync(self.a)
        for chat in Conversation.objects.exclude(kind='direct'):
            self.client.force_login(self.b)
            self.assertEqual(self.client.get(chat.get_absolute_url()).status_code,200)
            self.assertEqual(self.client.post(reverse('messaging:send',args=[chat.pk]),{'body':'club hello','client_id':uuid4()},HTTP_ACCEPT='application/json').status_code,200)
            self.client.force_login(self.c);self.assertEqual(self.client.get(chat.get_absolute_url()).status_code,404)
        member.delete();self.client.force_login(self.b)
        self.assertEqual(self.client.get(Conversation.objects.get(club=club).get_absolute_url()).status_code,404)

    def test_group_create_admin_and_removal(self):
        response=self.client.post(reverse('messaging:group_create'),{'name':'Study','members':[self.b.pk]})
        chat=Conversation.objects.get(name='Study');self.assertRedirects(response,chat.get_absolute_url())
        self.client.force_login(self.b)
        self.assertEqual(self.client.post(reverse('messaging:manage',args=[chat.pk]),{}).status_code,403)
        self.client.force_login(self.a)
        self.client.post(reverse('messaging:manage',args=[chat.pk]),{'name':'Study','members':[self.a.pk,self.c.pk],'admins':[self.a.pk]})
        self.client.force_login(self.b);self.assertEqual(self.client.get(chat.get_absolute_url()).status_code,404)
        self.client.force_login(self.c);self.assertEqual(self.client.get(chat.get_absolute_url()).status_code,200)

    def test_tabs_and_no_duplicate_search(self):
        club=Club.objects.create(name='Club',description='Club',manager=self.a)
        unified.sync(self.a)
        for tab in ['all','direct','marketplace','clubs','groups']:
            rows=self.client.get(reverse('messaging:updates'),{'tab':tab}).json()['conversations']
            self.assertTrue(all(tab=='all' or row['kind']==tab for row in rows))
        response=self.client.get(reverse('messaging:inbox'),{'q':'b'})
        self.assertEqual(len(response.context['users']),1)
        self.assertFalse(any(row['kind']=='direct' for row in response.context['rows']))
        self.assertEqual(response.context['users'][0]['conversation_url'],self.chat.get_absolute_url())

    def test_marketplace_preserved_import_and_shared_actions(self):
        listing=Listing.objects.create(title='Desk',description='Desk',price=5,category='furniture',seller=self.a)
        old=MarketplaceConversation.objects.create(listing=listing,buyer=self.b,seller=self.a,listing_title='Desk',listing_price=5)
        original=MarketplaceMessage.objects.create(conversation=old,sender=self.b,body='Old message')
        unified.sync(self.a);unified.sync(self.a)
        chat=Conversation.objects.get(marketplace=old)
        self.assertEqual(chat.messages.count(),1);self.assertEqual(chat.messages.get().marketplace_message,original)
        self.assertEqual(self.client.get(old.get_absolute_url()).status_code,200)
        services.send_message(chat,self.a,'Reply',uuid4())
        self.assertEqual(old.messages.count(),2)
        self.assertEqual(self.client.post(reverse('messaging:action',args=[chat.pk,chat.messages.first().pk]),{'action':'react','emoji':'🔥'}).status_code,200)
        self.assertEqual(old.listing_id,listing.pk)

    def test_unread_group_and_hidden_updates(self):
        chat=Conversation.objects.create(kind='groups',name='Private')
        Membership.objects.create(conversation=chat,user=self.a,admin=True)
        Membership.objects.create(conversation=chat,user=self.b)
        message=services.send_message(chat,self.a,'hello group',uuid4())
        self.assertGreater(services.unread_count(self.b),0)
        services.mark_read(chat,self.b,message.pk)
        self.client.force_login(self.b)
        self.client.post(reverse('messaging:action',args=[chat.pk,message.pk]),{'action':'hide'})
        response=self.client.get(reverse('messaging:history',args=[chat.pk]),{'loaded':message.pk}).json()
        self.assertEqual(response['hidden'],[message.pk])

    def test_club_manage_button_opens_existing_member_controls(self):
        club = Club.objects.create(name='Managed club', description='Club', manager=self.a)
        ClubMembership.objects.get_or_create(club=club, user=self.a)
        unified.sync(self.a)
        chat = Conversation.objects.get(club=club)
        response = self.client.get(reverse('messaging:manage', args=[chat.pk]))
        self.assertRedirects(response, reverse('clubs:manage', args=[club.slug]))
        self.assertContains(self.client.get(chat.get_absolute_url()), 'Manage members')
        ClubMembership.objects.create(club=club, user=self.b)
        self.client.force_login(self.b)
        self.assertEqual(self.client.get(reverse('messaging:manage', args=[chat.pk])).status_code, 403)

    def test_community_chat_manage_members_updates_real_membership_and_access(self):
        community = Community.objects.create(name='Managed community', description='Community', manager=self.a)
        CommunityMembership.objects.get_or_create(community=community, user=self.a)
        CommunityMembership.objects.create(community=community, user=self.b)
        unified.sync(self.a)
        chat = Conversation.objects.get(community=community)
        url = reverse('messaging:manage', args=[chat.pk])
        self.assertContains(self.client.get(url), 'Community members')
        # An owner cannot accidentally remove their own membership.
        response = self.client.post(url, {'members': [self.c.pk]})
        self.assertContains(response, 'The owner must remain a member.')
        self.assertTrue(community.memberships.filter(user=self.a).exists())
        response = self.client.post(url, {'members': [self.a.pk, self.c.pk]})
        self.assertRedirects(response, chat.get_absolute_url())
        self.assertFalse(community.memberships.filter(user=self.b).exists())
        self.assertTrue(community.memberships.filter(user=self.c).exists())
        self.client.force_login(self.b)
        self.assertEqual(self.client.get(chat.get_absolute_url()).status_code, 404)
        self.client.force_login(self.c)
        self.assertEqual(self.client.get(chat.get_absolute_url()).status_code, 200)
        self.assertEqual(self.client.post(url, {'members': [self.c.pk]}).status_code, 403)
        self.assertTrue(community.memberships.filter(user=self.a).exists())
