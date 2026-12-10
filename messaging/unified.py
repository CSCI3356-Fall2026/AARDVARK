"""Shared access rules and legacy Marketplace import. Original records are retained."""
from uuid import uuid5, NAMESPACE_URL
from django.db import transaction
from django.db.models import Q
from django.shortcuts import get_object_or_404
from django.core.exceptions import PermissionDenied
from .models import Conversation, Message, Membership


def accessible(user):
    return Conversation.objects.filter(
        Q(kind='direct', first=user) | Q(kind='direct', second=user) |
        Q(kind='marketplace', marketplace__buyer=user) | Q(kind='marketplace', marketplace__seller=user) |
        Q(kind='clubs', club__memberships__user=user) | Q(kind='clubs', club__manager=user) |
        Q(kind='groups', community__memberships__user=user) | Q(kind='groups', community__manager=user) |
        Q(kind='groups', community__isnull=True, memberships__user=user)).distinct()


def sync(user):
    from marketplace.messaging import conversations_for
    from clubs.models import Club
    from communities.models import Community
    for club in Club.objects.published().filter(Q(memberships__user=user)|Q(manager=user)).distinct():
        Conversation.objects.get_or_create(club=club, defaults={'kind':'clubs','name':club.name})
    for community in Community.objects.filter(Q(memberships__user=user)|Q(manager=user)).distinct():
        Conversation.objects.get_or_create(community=community, defaults={'kind':'groups','name':community.name})
    for old in conversations_for(user):
        chat,_=Conversation.objects.get_or_create(marketplace=old,defaults={'kind':'marketplace','name':old.title,'updated_at':old.updated_at})
        for message in old.messages.exclude(pk__in=Message.objects.filter(marketplace_message__isnull=False).values("marketplace_message_id")):
            copied,created=Message.objects.get_or_create(marketplace_message=message,defaults={'conversation':chat,'sender_id':message.sender_id,'body':message.body,'client_id':uuid5(NAMESPACE_URL,f'marketplace-message:{message.pk}')})
            if created:
                Message.objects.filter(pk=copied.pk).update(created_at=message.created_at)
        for who,stamp in [(old.buyer,old.buyer_read_at),(old.seller,old.seller_read_at)]:
            membership,created=Membership.objects.get_or_create(conversation=chat,user=who)
            if created and stamp:
                last=chat.messages.filter(created_at__lte=stamp).order_by('-pk').first()
                if last: membership.read_id=last.pk;membership.save()


def get_chat(user,pk):
    return get_object_or_404(accessible(user).select_related('first__profile','second__profile','club','community','marketplace__listing'),pk=pk)


def name(chat,user):
    if chat.kind=='direct':
        who=chat.second if chat.first_id==user.pk else chat.first
        return who.get_full_name() or who.username
    if chat.club_id:return chat.club.name
    if chat.community_id:return chat.community.name
    if chat.marketplace_id:return chat.marketplace.title
    return chat.name


def watermark(chat,user):
    if chat.kind=='direct':return chat.first_read_id if chat.first_id==user.pk else chat.second_read_id
    membership,_=Membership.objects.get_or_create(conversation=chat,user=user)
    return membership.read_id


def visible(chat,user):
    return chat.messages.exclude(hidden_for=user)


def can_manage(chat,user):
    if chat.club_id:return chat.club.manager_id==user.pk or chat.club.memberships.filter(user=user, is_admin=True).exists()
    if chat.community_id:return chat.community.manager_id==user.pk or chat.community.memberships.filter(user=user, is_admin=True).exists()
    return chat.kind=='groups' and chat.memberships.filter(user=user,admin=True).exists()
