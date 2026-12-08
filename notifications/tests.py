from accounts.test_utils import complete_student
from uuid import uuid4
from datetime import timedelta
from django.test import TestCase
from django.contrib.auth import get_user_model
from django.core.exceptions import PermissionDenied
from django.utils import timezone
from django.urls import reverse
from connections.models import Connection
from accounts.models import Profile,Major
from events.models import Event,RSVP
from messaging.models import Conversation,Membership
from messaging import services
from .models import Notification

class CriticalRequirementsTests(TestCase):
    def setUp(self):
        self.a=get_user_model().objects.create_user('alice','a@bc.edu')
        self.b=get_user_model().objects.create_user('bob','b@bc.edu')
        self.c=get_user_model().objects.create_user('carol','c@bc.edu')
        major=Major.objects.create(name='Computer Science')
        for user in [self.a,self.b,self.c]:
            profile=Profile.objects.create(user=user,class_year=2027);profile.majors.add(major)
            complete_student(profile.user)
        self.client.force_login(self.a)

    def test_connection_states_direction_removal_and_http(self):
        with self.assertRaises(PermissionDenied):services.start_conversation(self.a,self.b)
        relation=Connection.objects.create(from_user=self.b,to_user=self.a)
        with self.assertRaises(PermissionDenied):services.start_conversation(self.a,self.b)
        relation.status=Connection.Accepted;relation.save()
        chat=services.start_conversation(self.a,self.b)
        services.send_message(chat,self.b,'allowed',uuid4())
        relation.delete()
        with self.assertRaises(PermissionDenied):services.send_message(chat,self.a,'blocked',uuid4())
        self.assertEqual(self.client.post(reverse('messaging:start',args=[self.b.pk])).status_code,403)
        self.assertEqual(self.client.post(reverse('messaging:send',args=[chat.pk]),{'body':'bypass','client_id':uuid4()}).status_code,403)
        response=self.client.get(chat.get_absolute_url())
        self.assertContains(response,'allowed');self.assertFalse(response.context['can_send'])
        self.assertContains(response,'You must be connected with this student to send messages.')
        self.assertEqual(self.client.get(reverse('messaging:inbox'),{'q':'bob'}).context['users'],[])
        self.assertContains(self.client.get(reverse('accounts:student',args=[self.b.pk])),'Connect')

    def test_request_rsvp_dedup_and_self(self):
        self.client.post(reverse('connections:send',args=[self.b.pk]))
        self.client.post(reverse('connections:send',args=[self.b.pk]))
        self.assertEqual(Notification.objects.filter(recipient=self.b,kind='connection').count(),1)
        event=Event.objects.create(title='Meetup',organizer=self.a,starts_at=timezone.now()+timedelta(days=5),location='Campus',description='Meet')
        RSVP.objects.get_or_create(event=event,student=self.b);RSVP.objects.get_or_create(event=event,student=self.b)
        RSVP.objects.create(event=event,student=self.a)
        self.assertEqual(Notification.objects.filter(kind='rsvp').count(),1)
        self.assertEqual(Notification.objects.get(kind='rsvp').recipient,self.a)

    def test_message_coalescing_read_security_and_links(self):
        Connection.objects.create(from_user=self.a,to_user=self.b,status=Connection.Accepted)
        chat=services.start_conversation(self.a,self.b)
        for _ in range(2):message=services.send_message(chat,self.a,'Hello',uuid4())
        self.assertEqual(Notification.objects.filter(kind='message').count(),1)
        self.client.force_login(self.b)
        notice=Notification.objects.get(kind='message')
        data=self.client.get('/notifications/updates/').json()
        self.assertEqual(data['unread'],1);self.assertEqual(data['items'][0]['url'],chat.get_absolute_url())
        services.mark_read(chat,self.b,message.pk)
        self.assertEqual(self.client.get('/notifications/updates/').json()['unread'],0)
        self.client.force_login(self.c)
        self.assertEqual(self.client.post(f'/notifications/{notice.pk}/read/').status_code,404)
        self.assertEqual(self.client.get('/notifications/updates/').json()['items'],[])
        self.client.logout();self.assertEqual(self.client.get('/notifications/updates/').status_code,302)

    def test_group_membership_notifications_and_privacy(self):
        chat=Conversation.objects.create(kind='groups',name='Study')
        Membership.objects.create(conversation=chat,user=self.a,admin=True)
        Membership.objects.create(conversation=chat,user=self.b)
        services.send_message(chat,self.a,'Private group message',uuid4())
        self.assertEqual(list(Notification.objects.values_list('recipient_id',flat=True)),[self.b.pk])
        chat.memberships.filter(user=self.b).delete()
        self.client.force_login(self.b)
        self.assertEqual(self.client.get('/notifications/updates/').json()['items'],[])

    def test_mark_all_read_persistence(self):
        Connection.objects.create(from_user=self.b,to_user=self.a)
        self.assertEqual(self.client.get('/notifications/updates/').json()['unread'],1)
        self.client.post('/notifications/read-all/')
        self.assertEqual(self.client.get('/notifications/updates/').json()['unread'],0)

    def test_marketplace_and_club_notifications(self):
        from marketplace.models import Listing,MarketplaceConversation
        from marketplace.messaging import send_message
        from clubs.models import Club,ClubMembership
        from messaging import unified
        listing=Listing.objects.create(title='Desk',description='Desk',price=5,category='furniture',seller=self.a)
        market=MarketplaceConversation.objects.create(listing=listing,buyer=self.b,seller=self.a,listing_title='Desk',listing_price=5)
        send_message(conversation=market,sender=self.b,body='Question')
        self.assertEqual(Notification.objects.filter(recipient=self.a,marketplace=market).count(),1)
        club=Club.objects.create(name='Club',description='Club',manager=self.a)
        ClubMembership.objects.create(club=club,user=self.b)
        unified.sync(self.a)
        chat=Conversation.objects.get(club=club)
        services.send_message(chat,self.a,'Club message',uuid4())
        self.assertEqual(Notification.objects.filter(recipient=self.b,conversation=chat).count(),1)
        self.assertFalse(Notification.objects.filter(recipient=self.a,conversation=chat).exists())

    def test_rsvp_host_manager_and_rollback(self):
        from clubs.models import Club
        from django.db import transaction
        club=Club.objects.create(name='Club',description='Club',manager=self.c)
        event=Event.objects.create(title='Host event',organizer=self.a,club=club,starts_at=timezone.now()+timedelta(days=5),location='Campus',description='Meet')
        RSVP.objects.create(event=event,student=self.b)
        self.assertSetEqual(set(Notification.objects.filter(event=event).values_list('recipient_id',flat=True)),{self.a.pk,self.c.pk})
        try:
            with transaction.atomic():
                Connection.objects.create(from_user=self.b,to_user=self.a)
                raise ValueError('rollback')
        except ValueError:pass
        self.assertFalse(Notification.objects.filter(kind='connection').exists())


    def test_declined_request_and_pending_http_cannot_message(self):
        relation=Connection.objects.create(from_user=self.a,to_user=self.b)
        for declined in [False,True]:
            if declined:
                self.client.force_login(self.b)
                self.client.post(reverse('connections:decline',args=[relation.pk]))
                self.client.force_login(self.a)
            self.assertEqual(self.client.post(reverse('messaging:start',args=[self.b.pk])).status_code,403)
            with self.assertRaises(PermissionDenied):services.start_conversation(self.a,self.b)
        self.assertFalse(Conversation.objects.exists())

    def test_notification_preview_uses_trigger_message_and_respects_hide(self):
        Connection.objects.create(from_user=self.a,to_user=self.b,status=Connection.Accepted)
        chat=services.start_conversation(self.a,self.b)
        first=services.send_message(chat,self.a,'Incoming preview',uuid4())
        services.send_message(chat,self.b,'My later reply',uuid4())
        self.client.force_login(self.b)
        items=self.client.get('/notifications/updates/').json()['items']
        self.assertEqual(len(items),1)
        self.assertIn('Incoming preview',items[0]['text'])
        self.assertNotIn('My later reply',items[0]['text'])
        first.hidden_for.add(self.b)
        self.assertEqual(self.client.get('/notifications/updates/').json()['items'],[])

    def test_notification_mutations_require_csrf(self):
        from django.test import Client
        connection=Connection.objects.create(from_user=self.b,to_user=self.a)
        notice=Notification.objects.get(connection=connection)
        client=Client(enforce_csrf_checks=True);client.force_login(self.a)
        for url in ['/notifications/read-all/',f'/notifications/{notice.pk}/read/']:
            self.assertEqual(client.post(url).status_code,403)
            self.assertEqual(self.client.get(url).status_code,405)
        notice.refresh_from_db();self.assertFalse(notice.read)
