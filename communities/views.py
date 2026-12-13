from django.contrib import messages
from django.db.models import Count, Q
from django.shortcuts import get_object_or_404, redirect
from django.urls import reverse
from django.db import transaction
from django.views.decorators.http import require_GET, require_http_methods, require_POST

from frontend.views import _page
from .forms import CommunityForm, CommunityEditForm, TransferManagerForm
from .models import Community, CommunityMembership
from events.models import Event
from messaging.models import Conversation

# Create your views here.

def _my_communities_rail(user, current=None):
    """The communities this user belongs to, listed in the left column."""
    communities = Community.objects.filter(Q(memberships__user=user) | Q(manager=user)).distinct().order_by("name")
    return [
        {
            "name": community.name,
            "url": reverse("communities:detail", args=[community.slug]),
            "image_url": community.logo.url if community.logo else "",
            "selected": current is not None and community.pk == current.pk,
        }
        for community in communities
    ]


@require_GET
def index(request):
    """Open the user's first community, or show an empty state if they have none."""
    first = Community.objects.filter(Q(memberships__user=request.user) | Q(manager=request.user)).distinct().order_by("name").first()
    if first:
        return redirect("communities:detail", slug=first.slug)
    return _page(request, "clubs/community.html", "Community", "community", groups=[], community=None)


@require_GET
def detail(request, slug):
    community = get_object_or_404(Community, slug=slug)
    visible_events = Event.objects.visible_to(request.user).filter(community=community)
    return _page(request, "clubs/community.html", "Community", "community",
                 groups=_my_communities_rail(request.user, current=community),
                 community=community,
                 member_count=community.memberships.count(),
                 is_member=community.memberships.filter(user=request.user).exists(),
                 can_manage_members=(community.is_manager(request.user) or community.memberships.filter(user=request.user, is_admin=True).exists()), is_manager=community.is_manager(request.user),
                 event_count=visible_events.upcoming().count(),
                 upcoming_events=visible_events.upcoming())


@require_POST
def join(request, slug):
    community = get_object_or_404(Community, slug=slug)
    _, created = CommunityMembership.objects.get_or_create(community=community, user=request.user)
    if created:
        messages.success(request, f"You joined {community.name}.")
    return redirect("communities:detail", slug=community.slug)


@require_POST
def leave(request, slug):
    community = get_object_or_404(Community, slug=slug)
    # Managers must hand off the role before leaving
    if community.is_manager(request.user):
        messages.error(request, "Transfer the community to another member before you leave.")
        return redirect(reverse("communities:edit", args=[community.slug]) + "#transfer")
    deleted, _ = CommunityMembership.objects.filter(community=community, user=request.user).delete()
    if deleted:
        messages.success(request, f"You left {community.name}.")
    return redirect("communities:index")

@require_GET
def browse(request):
    """Every community, optionally filtered by a search term."""
    query = request.GET.get("q", "").strip()[:100]
    communities = Community.objects.annotate(member_count=Count("memberships")).order_by("name")
    if query:
        communities = communities.filter(Q(name__icontains=query) | Q(description__icontains=query))
    my_community_ids = set(
        CommunityMembership.objects.filter(user=request.user).values_list("community_id", flat=True)
    )
    return _page(request, "clubs/community_browse.html", "Browse Communities", "community",
                 communities=communities, query=query, my_community_ids=my_community_ids)

@require_http_methods(["GET", "POST"])
def create(request):
    """Any student can start a community. They become its manager and first member."""
    form = CommunityForm(request.POST or None, request.FILES or None)
    if request.method == "POST" and form.is_valid():
        with transaction.atomic():
            community = form.save(commit=False)
            community.manager = request.user
            community.save()
            CommunityMembership.objects.get_or_create(community=community, user=request.user)
        messages.success(request, f"You created {community.name}. You're its owner.")
        return redirect("communities:detail", slug=community.slug)
    return _page(request, "clubs/community_create.html", "Create Community", "community", form=form)

@require_http_methods(["GET", "POST"])
def edit(request, slug):
    """The manager can change the community's name, description and logo."""
    community = get_object_or_404(Community, slug=slug)
    if not community.is_manager(request.user):
        messages.error(request, "Only the community's owner can edit it.")
        return redirect("communities:detail", slug=community.slug)
    form = CommunityEditForm(request.POST or None, request.FILES or None,
                             instance=Community.objects.get(pk=community.pk))
    if request.method == "POST" and form.is_valid():
        with transaction.atomic():
            form.save()
        messages.success(request, "Your changes were saved.")
        return redirect("communities:detail", slug=community.slug)
    transfer_form = TransferManagerForm(community=community)
    return _page(request, "clubs/community_edit.html", "Edit Community", "community",
                 form=form, community=community, transfer_form=transfer_form,
                 can_transfer=transfer_form.fields["new_manager"].queryset.exists(),
                 can_delete=not community.memberships.exclude(user=request.user).exists())

@require_POST
def transfer(request, slug):
    """The manager hands the community to another member."""
    community = get_object_or_404(Community, slug=slug)
    if not community.is_manager(request.user):
        messages.error(request, "Only the community's owner can transfer it.")
        return redirect("communities:detail", slug=community.slug)
    form = TransferManagerForm(request.POST, community=community)
    if not form.is_valid():
        messages.error(request, "Choose a member to make the new owner.")
        return redirect(reverse("communities:edit", args=[community.slug]) + "#transfer")
    new_manager = form.cleaned_data["new_manager"]
    community.manager = new_manager
    community.save(update_fields=["manager"])
    messages.success(request, f"{new_manager.get_full_name() or new_manager.email} is now the owner of {community.name}.")
    return redirect("communities:detail", slug=community.slug)

@require_POST
def delete(request, slug):
    """(delete) A manager who is the only member can delete the community."""
    community = get_object_or_404(Community, slug=slug)
    if not community.is_manager(request.user):
        messages.error(request, "Only the community's owner can delete it.")
        return redirect("communities:detail", slug=community.slug)
    if community.memberships.exclude(user=request.user).exists():
        messages.error(request, "Other students are in this community. Transfer it instead.")
        return redirect(reverse("communities:edit", args=[community.slug]) + "#transfer")
    if request.POST.get("confirm") != "yes":
        messages.error(request, "Check the box to confirm you want to delete the community.")
        return redirect(reverse("communities:edit", args=[community.slug]) + "#transfer")
    name = community.name
    if community.logo:
        community.logo.delete(save=False)
    community.delete()
    messages.success(request, f"You deleted {name}.")
    return redirect("communities:index")

@require_GET
def group_chat(request, slug):
    """Open this community's group chat in Messages, creating it the first time."""
    community = get_object_or_404(Community, slug=slug)
    is_member = community.memberships.filter(user=request.user).exists()
    if not (is_member or community.is_manager(request.user)):
        messages.error(request, "Join the community to use its group chat.")
        return redirect("communities:detail", slug=community.slug)
    chat, _ = Conversation.objects.get_or_create(
        community=community, defaults={"kind": "groups", "name": community.name})
    return redirect(chat)

@require_GET
def manage_members(request, slug):
    from django.core.exceptions import PermissionDenied
    community = get_object_or_404(Community, slug=slug)
    if not community.is_manager(request.user):
        raise PermissionDenied
    chat, _ = Conversation.objects.get_or_create(community=community, defaults={"kind": "groups", "name": community.name})
    return redirect("messaging:manage", pk=chat.pk)
