from django.db.models import Q
from django.urls import reverse
from .models import Notification


def notify(recipient_id,actor_id,kind,key,**kwargs):
    if recipient_id != actor_id:
        Notification.objects.update_or_create(recipient_id=recipient_id,key=key,defaults={"actor_id":actor_id,"kind":kind,"read":False,**kwargs})


def read_conversation(chat,user,message_id):
    Notification.objects.filter(recipient=user,conversation=chat,message_id__lte=message_id).update(read=True)
    if chat.marketplace_id:
        message=chat.messages.filter(pk__lte=message_id,marketplace_message__isnull=False).order_by('-pk').first()
        if message:Notification.objects.filter(recipient=user,marketplace_id=chat.marketplace_id,message_id__lte=message.marketplace_message_id).update(read=True)


def payload(notice,user):
    from messaging.unified import accessible,visible
    actor=notice.actor.get_full_name() or notice.actor.username
    profile=getattr(notice.actor,"profile",None)
    photo=profile.photo.url if profile and profile.photo else ""
    url="";text=""
    if notice.kind == "invitation":
        invite = notice.invitation
        if not invite or invite.recipient_id != user.pk or invite.status != "pending":
            return None
        group = invite.club or invite.community
        text = f"{actor} invited you to join {group.name}."
        url = reverse("clubs:invitation", args=[invite.pk])
    elif notice.kind == "report":
        if not user.is_staff or not user.has_perm("notifications.view_contentreport") or not notice.report_id:
            return None
        text = "A student submitted a content report for review."
        url = reverse("admin:notifications_contentreport_change", args=[notice.report_id])
    elif notice.kind=="connection":
        if not notice.connection or notice.connection.to_user_id!=user.pk or notice.connection.status!='pending':return None
        text=f"{actor} sent you a connection request."
        url=reverse('connections:index')+'?tab=received'
    elif notice.kind=="rsvp":
        from events.models import Event, RSVP
        if not Event.objects.visible_to(user).filter(pk=notice.event_id).exists():return None
        if not RSVP.objects.filter(event_id=notice.event_id, student_id=notice.actor_id).exists():return None
        text=f"{actor} RSVP’d to your event: {notice.event.title}."
        url=notice.event.get_absolute_url()
    elif notice.kind=="club":
        club=notice.club
        if not club:return None
        what=notice.key.split(":")[0]
        if club.logo:photo=club.logo.url
        if what in {"club-join-request", "club-join-result"}:
            join = notice.club_join_request
            if not join or not club.is_published:
                return None
            if what == "club-join-request":
                if club.manager_id != user.pk or join.status != "pending":
                    return None
                text = f"{actor} requested to join {club.name}."
                url = reverse("clubs:manage", args=[club.slug]) + "#join-requests"
            else:
                if join.student_id != user.pk or join.status not in {"approved", "declined"}:
                    return None
                text = f"Your request to join {club.name} was {join.get_status_display().lower()}."
                url = reverse("clubs:detail", args=[club.slug])
        elif what=="club-approved":
            if club.status!="published":return None
            text=f"Your club {club.name} was approved and is now live."
            url=reverse("clubs:detail",args=[club.slug])
        elif what=="club-rejected":
            if club.status!="rejected" or club.applicant_id!=user.pk:return None
            text=f"Your application for {club.name} wasn't approved: {club.review_note}"
            url=reverse("clubs:applications")
        elif what=="club-officer":
            if club.status!="pending" or club.officer_status!="waiting" or club.officer_email.lower()!=(user.email or "").lower():return None
            text=f"{actor} listed you as an officer or advisor of {club.name}. Please confirm."
            url=reverse("clubs:index")
        elif what=="club-review":
            if not user.is_staff or club.status!="pending":return None
            text=f"{actor} applied to register {club.name}."
            url=reverse("clubs:review")
        else:return None
    elif notice.kind == "lostfound":
        claim = notice.claim
        if not claim or user.pk not in {claim.claimant_id, claim.item.finder_id}:
            return None
        what = notice.key.split(":")[0]
        url = claim.get_absolute_url()
        if what == "claim-created":
            if user.pk != claim.item.finder_id or claim.status != "pending":
                return None
            text = f"{actor} submitted a claim for {claim.item.title}."
        elif what == "claim-status":
            text = f"The claim for {claim.item.title} is now {claim.get_status_display().lower()}."
        elif what == "claim-message":
            message = claim.messages.filter(pk=notice.message_id).first()
            if not message:
                return None
            text = f"{actor} about {claim.item.title}: {message.body[:100]}"
        else:
            return None
    elif notice.kind=="message":
        if notice.marketplace_id:
            old=notice.marketplace
            if user.pk not in [old.buyer_id,old.seller_id]:return None
            chat=accessible(user).filter(marketplace=old).first()
            message=visible(chat,user).filter(marketplace_message_id=notice.message_id).first() if chat else old.messages.filter(pk=notice.message_id).first()
            url=chat.get_absolute_url() if chat else old.get_absolute_url()
        else:
            chat=accessible(user).filter(pk=notice.conversation_id).first()
            if not chat:return None
            message=visible(chat,user).filter(pk=notice.message_id).first();url=chat.get_absolute_url()
        if not message:return None
        preview='This message was deleted' if message and getattr(message,'deleted',False) else message.body[:100] if message else 'New message'
        text=f"{actor}: {preview}"
    return {"id":notice.pk,"text":text,"photo":photo,"kind":notice.kind,"read":notice.read,"time":notice.updated_at.isoformat(),"url":url}


def inbox(user):
    result=[]
    for notice in Notification.objects.filter(recipient=user).select_related('actor__profile','connection','event','marketplace','club','club_join_request','claim__item'):
        item=payload(notice,user)
        if item:result.append(item)
    return result


def notify_claim_status(claim, actor):
    recipient = claim.claimant_id if actor.pk == claim.item.finder_id else claim.item.finder_id
    notify(recipient, actor.pk, "lostfound", f"claim-status:{claim.pk}", claim=claim)
