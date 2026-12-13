from accounts.discovery import completed_students
from uuid import uuid4
from django.contrib.auth import get_user_model
from django.contrib.auth.decorators import login_required
from django.http import JsonResponse
from django.urls import reverse
from django.shortcuts import get_object_or_404, redirect, render
from django.db.models import Q
from django.views.decorators.http import require_GET, require_POST
from django.views.decorators.cache import never_cache
from .forms import MessageForm
from .models import Message, Conversation, Membership, Reaction
from . import unified
from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.views.decorators.http import require_http_methods
from connections.permissions import connected
from . import services
from accounts.templatetags.profile_tags import initials


def photo_data(image):
    return {"photo": image.url if image else "", "photo_key": image.name if image else ""}


def person(user):
    profile = getattr(user, "profile", None)
    return {"id": user.pk, "initials": initials(user), "name": user.get_full_name() or user.username,
            **photo_data(profile.photo if profile else None),
            "profile_url": f"/profile/{user.pk}/"}


def conversation_person(chat, user):
    if chat.kind == "direct":
        return person(services.other_user(chat, user))
    result = {"name": unified.name(chat, user), "photo": "", "profile_url": None}
    if chat.club_id:
        result.update(profile_url=reverse("clubs:detail", args=[chat.club.slug]), **photo_data(chat.club.logo))
    elif chat.community_id:
        result.update(profile_url=reverse("communities:detail", args=[chat.community.slug]), **photo_data(chat.community.logo))
    elif chat.marketplace_id:
        listing = chat.marketplace.listing
        if listing:
            result.update(profile_url=listing.get_absolute_url(), **photo_data(listing.photo))
    else:
        result["profile_url"] = reverse("messaging:members", args=[chat.pk])
    return result


EMOJIS = ["👍", "❤️", "😂", "😮", "😢", "🔥"]


def message_data(message, user):
    reactions = {}
    for reaction in message.reactions.all():
        item = reactions.setdefault(reaction.emoji, {"emoji":reaction.emoji,"count":0,"mine":False})
        item["count"] += 1
        item["mine"] |= reaction.user_id == user.pk
    return {"id": message.pk, "body": "This message was deleted" if message.deleted else message.body,
            "deleted":message.deleted, "mine":message.sender_id == user.pk,
            "sender":person(message.sender), "reactions":list(reactions.values()) if not message.deleted else [],
            "action_url":reverse("messaging:action", args=[message.conversation_id,message.pk]),
            "created_at":message.created_at.isoformat()}


def thread(request, pk):
    return unified.get_chat(request.user,pk)


def sidebar(user, query, tab="all"):
    rows=[]
    for chat in unified.accessible(user).select_related("first__profile","second__profile","club","community","marketplace__listing"):
        if tab != "all" and chat.kind != tab:continue
        title=unified.name(chat,user)
        if query and (chat.kind=="direct" or query.lower() not in title.lower()):continue
        last=unified.visible(chat,user).order_by("-pk").first()
        if chat.marketplace_id and chat.marketplace.seller_id == user.pk and not chat.messages.exists():
            continue
        recipient = conversation_person(chat, user)
        recipient["name"]=title
        rows.append({"id":chat.pk,"url":(chat.marketplace.get_absolute_url() if chat.marketplace_id else chat.get_absolute_url())+"?tab="+tab,"person":recipient,
            "kind":chat.kind,"label":chat.get_kind_display(),
            "preview":("This message was deleted" if last and last.deleted else last.body if last else "Start the conversation")[:120],
            "time":last.created_at.isoformat() if last else "",
            "sort_time":last.created_at if last else chat.created_at,
            "unread":unified.visible(chat,user).exclude(sender=user).filter(pk__gt=unified.watermark(chat,user)).count()})
    rows.sort(key=lambda row:(row["sort_time"],row["id"]),reverse=True)
    for row in rows:row.pop("sort_time")
    return rows


def tab_for(request):
    tab=request.GET.get("tab","all")
    return tab if tab in {"all","direct","marketplace","clubs","groups"} else "all"


@login_required
@never_cache
@require_GET
def inbox(request, pk=None, forced_tab=None):
    return render_inbox(request, pk, forced_tab)


def render_inbox(request, pk=None, forced_tab=None, bound_form=None):
    unified.sync(request.user)
    active = thread(request, pk) if pk is not None else None
    history = list(unified.visible(active,request.user).select_related("sender__profile").prefetch_related("reactions").order_by("-pk")[:50])[::-1] if active else []
    query = request.GET.get("q", "").strip()[:100]
    selected_tab=forced_tab or tab_for(request)
    users = []
    if query:
        from connections.permissions import connected_ids
        users = [person(u) for u in completed_students().filter(pk__in=connected_ids(request.user)).exclude(pk=request.user.pk).filter(
            Q(first_name__icontains=query) | Q(last_name__icontains=query) | Q(username__icontains=query)).select_related("profile")[:20]]
    for student in users:
        existing=Conversation.objects.filter(kind="direct").filter(Q(first=request.user,second_id=student["id"])|Q(second=request.user,first_id=student["id"])).first()
        student["conversation_url"]=existing.get_absolute_url() if existing else ""
    from connections.permissions import connected
    can_send = not active or active.kind != "direct" or connected(request.user,services.other_user(active,request.user))
    recipient = conversation_person(active, request.user) if active else None
    return render(request, "direct/inbox.html", {"title": "Messages", "section": "messages",
        "can_send":can_send, "emojis":EMOJIS, "active": active, "recipient": recipient, "tab":selected_tab, "tabs":[("all","All"),("direct","Direct"),("marketplace","Marketplace"),("clubs","Clubs"),("groups","Groups")], "can_manage":unified.can_manage(active,request.user) if active else False,
        "history": [message_data(m, request.user) for m in history], "rows": sidebar(request.user, query, selected_tab),
        "query": query, "users": users, "form": bound_form or MessageForm(initial={"client_id": uuid4()}),
        "has_older": bool(history and active.messages.filter(pk__lt=history[0].pk).exists())})


@login_required
@require_POST
def start(request, user_id):
    recipient = get_object_or_404(completed_students(), pk=user_id)
    return redirect(services.start_conversation(request.user, recipient))


@login_required
@never_cache
@require_GET
def updates(request):
    query = request.GET.get("q", "").strip()[:100]
    unified.sync(request.user)
    return JsonResponse({"conversations": sidebar(request.user, query, tab_for(request)), "unread": total_unread(request.user)})


@login_required
@never_cache
@require_GET
def history(request, pk):
    conversation = thread(request, pk)
    try:
        after = int(request.GET.get("after", 0))
        before = int(request.GET.get("before", 0))
        if min(after, before) < 0 or max(after, before) > 9223372036854775807:
            raise ValueError
    except (ValueError, TypeError):
        return JsonResponse({"error": "Invalid message cursor."}, status=400)
    messages = unified.visible(conversation,request.user).select_related("sender__profile").prefetch_related("reactions")
    if before:
        batch = list(messages.filter(pk__lt=before).order_by("-pk")[:50])[::-1]
    else:
        batch = list(messages.filter(pk__gt=after).order_by("pk")[:100])
    try:
        values = [value for value in request.GET.get("loaded", "").split(",") if value]
        if len(values) > 1000:
            raise ValueError
        loaded = [int(value) for value in values]
        if any(value < 0 or value > 9223372036854775807 for value in loaded):
            raise ValueError
    except ValueError:
        return JsonResponse({"error":"Invalid loaded messages."},status=400)
    changed=messages.filter(pk__in=loaded)
    hidden=list(conversation.messages.filter(pk__in=loaded,hidden_for=request.user).values_list("pk",flat=True))
    return JsonResponse({"messages": [message_data(m, request.user) for m in batch],
                         "changed":[message_data(m,request.user) for m in changed], "hidden":hidden, "can_send":conversation.kind!="direct" or connected(request.user,services.other_user(conversation,request.user)),
                         "has_older": bool(batch and messages.filter(pk__lt=batch[0].pk).exists()),
                         "has_more": bool(batch and messages.filter(pk__gt=batch[-1].pk).exists())})


@login_required
@never_cache
@require_POST
def send(request, pk):
    conversation = thread(request, pk)
    form = MessageForm(request.POST)
    if not form.is_valid():
        return JsonResponse({"error": "Enter a message of 1–5000 characters and a valid request ID."}, status=400)
    message = services.send_message(conversation, request.user, **form.cleaned_data)
    if request.headers.get("Accept") != "application/json":
        return redirect(conversation)
    return JsonResponse({"message": message_data(message, request.user)})


@login_required
@never_cache
@require_POST
def read(request, pk):
    conversation = thread(request, pk)
    try:
        message_id = int(request.POST.get("message_id", ""))
    except (ValueError, TypeError):
        return JsonResponse({"error": "Invalid message ID."}, status=400)
    get_object_or_404(Message, conversation=conversation, pk=message_id)
    services.mark_read(conversation, request.user, message_id)
    return JsonResponse({"ok": True})


def total_unread(user):
    unified.sync(user)
    return services.unread_count(user)


@login_required
@never_cache
@require_GET
def unread(request):
    return JsonResponse({"unread": total_unread(request.user)})


@login_required
@require_POST
@transaction.atomic
def action(request, pk, message_id):
    chat=thread(request,pk)
    message=get_object_or_404(unified.visible(chat,request.user).select_for_update(),pk=message_id)
    operation=request.POST.get("action")
    if operation=="hide":message.hidden_for.add(request.user)
    elif operation=="delete":
        if message.sender_id!=request.user.pk:raise PermissionDenied
        message.deleted=True;message.body="";message.save(update_fields=["deleted","body"])
        message.reactions.all().delete()
        if message.marketplace_message_id:
            message.marketplace_message.body="This message was deleted";message.marketplace_message.save(update_fields=["body"])
    elif operation=="react":
        emoji=request.POST.get("emoji")
        if emoji not in EMOJIS or message.deleted:return JsonResponse({"error":"Invalid reaction."},status=400)
        reaction=Reaction.objects.filter(message=message,user=request.user).first()
        if reaction and reaction.emoji==emoji:reaction.delete()
        else:Reaction.objects.update_or_create(message=message,user=request.user,defaults={"emoji":emoji})
    else:return JsonResponse({"error":"Invalid action."},status=400)
    return JsonResponse({"ok":True})


@login_required
@require_http_methods(["GET","POST"])
def group_create(request):
    from django import forms
    class GroupForm(forms.Form):
        name=forms.CharField(max_length=150)
        members=forms.ModelMultipleChoiceField(queryset=completed_students().exclude(pk=request.user.pk),widget=forms.CheckboxSelectMultiple)
    form=GroupForm(request.POST if request.method=="POST" else None)
    if request.method=="POST" and form.is_valid():
        with transaction.atomic():
            chat=Conversation.objects.create(kind="groups",name=form.cleaned_data["name"])
            Membership.objects.create(conversation=chat,user=request.user,admin=True)
            Membership.objects.bulk_create([Membership(conversation=chat,user=u) for u in form.cleaned_data["members"]])
        return redirect(chat)
    return render(request,"direct/manage.html",{"title":"New group","section":"messages","form":form})


@login_required
@require_http_methods(["GET","POST"])
def manage(request,pk):
    from django import forms
    chat=thread(request,pk)
    if not unified.can_manage(chat,request.user):raise PermissionDenied
    if chat.club_id:return redirect("clubs:team", slug=chat.club.slug)
    if chat.community_id and not chat.community.is_manager(request.user):
        return redirect("communities:team", slug=chat.community.slug)
    if chat.community_id:
        from communities.models import Community, CommunityMembership
        class CommunityMembersForm(forms.Form):
            members = forms.ModelMultipleChoiceField(
                queryset=get_user_model().objects.filter(Q(pk__in=completed_students().values("pk")) | Q(community_memberships__community=chat.community)).distinct(), widget=forms.CheckboxSelectMultiple,
                label="Community members", help_text="Keep the owner selected. Changes also apply to community chat access.")

            def clean_members(self):
                members = self.cleaned_data["members"]
                if not members.filter(pk=request.user.pk).exists():
                    raise forms.ValidationError("The owner must remain a member. Transfer ownership before leaving.")
                return members

        form = CommunityMembersForm(
            request.POST if request.method == "POST" else None,
            initial={"members": chat.community.memberships.values_list("user_id", flat=True)})
        form.fields["members"].label_from_instance = lambda user: user.get_full_name() or user.email
        if request.method == "POST" and form.is_valid():
            with transaction.atomic():
                community = Community.objects.select_for_update().get(pk=chat.community_id)
                if not community.is_manager(request.user):
                    raise PermissionDenied
                members = form.cleaned_data["members"]
                community.memberships.exclude(user__in=members).delete()
                for user in members:
                    CommunityMembership.objects.get_or_create(community=community, user=user)
            return redirect(chat)
        return render(request, "direct/manage.html", {"title": "Manage community members", "section": "messages", "form": form})
    group_students = get_user_model().objects.filter(Q(pk__in=completed_students().values("pk")) | Q(pk__in=chat.memberships.values("user_id")))
    class MembersForm(forms.Form):
        name=forms.CharField(max_length=150)
        members=forms.ModelMultipleChoiceField(queryset=group_students,widget=forms.CheckboxSelectMultiple)
        admins=forms.ModelMultipleChoiceField(queryset=group_students,widget=forms.CheckboxSelectMultiple)
        def clean(self):
            data=super().clean()
            if data.get("members") is not None and data.get("admins") is not None:
                if not set(data["admins"]).issubset(set(data["members"])) or not data["admins"]:
                    raise forms.ValidationError("Keep at least one administrator, and ensure all administrators are members.")
            return data
    form=MembersForm(request.POST if request.method=="POST" else None,initial={"name":chat.name,"members":chat.memberships.values_list("user_id",flat=True),"admins":chat.memberships.filter(admin=True).values_list("user_id",flat=True)})
    for field in ("members", "admins"):
        form.fields[field].label_from_instance = lambda user: user.get_full_name() or user.email
    if request.method=="POST" and form.is_valid():
        with transaction.atomic():
            Conversation.objects.select_for_update().get(pk=chat.pk)
            if not unified.can_manage(chat,request.user):raise PermissionDenied
            chat.name=form.cleaned_data["name"];chat.save(update_fields=["name"])
            members=form.cleaned_data["members"];admins=set(form.cleaned_data["admins"].values_list("pk",flat=True))
            chat.memberships.exclude(user__in=members).delete()
            for user in members:Membership.objects.update_or_create(conversation=chat,user=user,defaults={"admin":user.pk in admins})
        return redirect("messaging:inbox")
    return render(request,"direct/manage.html",{"title":"Manage group","section":"messages","form":form})


@login_required
@require_http_methods(["GET","POST"])
def market_redirect(request,pk):
    from marketplace.messaging import conversations_for, send_message
    from marketplace.forms import MessageForm as MarketForm
    old=get_object_or_404(conversations_for(request.user),pk=pk)
    form=MarketForm(request.POST if request.method=="POST" else None)
    if request.method=="POST" and form.is_valid():
        send_message(conversation=old,sender=request.user,body=form.cleaned_data["body"])
        return redirect(old)
    unified.sync(request.user)
    return render_inbox(request,pk=Conversation.objects.get(marketplace=old).pk,forced_tab="marketplace",bound_form=form if form.errors else None)


@login_required
@require_GET
def market_inbox(request):
    return inbox(request,forced_tab="marketplace")


@login_required
@require_GET
def club_inbox(request):
    return inbox(request,forced_tab="clubs")


@login_required
@require_GET
def members(request, pk):
    chat = thread(request, pk)
    if chat.kind != "groups" or chat.community_id:
        from django.http import Http404
        raise Http404
    can_manage = unified.can_manage(chat, request.user)
    memberships = chat.memberships.select_related("user__profile")
    if not can_manage:
        memberships = memberships.filter(user_id__in=completed_students().values("pk"))
    return render(request, "direct/members.html", {"title": chat.name, "section": "messages", "chat": chat,
                  "memberships": memberships.order_by("-admin", "user__first_name", "user__last_name"), "can_manage": can_manage})


@login_required
@require_http_methods(["GET", "POST"])
def leave_group(request, pk):
    from django.contrib import messages
    from django.http import Http404
    chat = thread(request, pk)
    if chat.kind != "groups" or chat.community_id:
        raise Http404
    error = ""
    if request.method == "POST":
        with transaction.atomic():
            Conversation.objects.select_for_update().get(pk=chat.pk)
            member = get_object_or_404(Membership, conversation=chat, user=request.user)
            if member.admin and chat.memberships.exclude(user=request.user).exists() and not chat.memberships.filter(admin=True).exclude(user=request.user).exists():
                error = "Assign another administrator in Manage members before leaving this group."
            elif request.POST.get("confirm") != "yes":
                error = "Confirm that you want to leave the group."
            else:
                member.delete()
                messages.success(request, "You left the group.")
                return redirect("messaging:inbox")
    return render(request, "direct/leave.html", {"title": "Leave group", "section": "messages", "chat": chat, "error": error,
                  "can_manage": unified.can_manage(chat, request.user)})
