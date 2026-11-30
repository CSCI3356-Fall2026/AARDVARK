from django.contrib import messages
from django.db.models import Count, Q
from django.shortcuts import get_object_or_404, redirect
from django.urls import reverse
from django.db import transaction
from django.views.decorators.http import require_GET, require_http_methods, require_POST

from frontend.views import _page
from .forms import CommunityForm, CommunityEditForm
from .models import Community, CommunityMembership

# Create your views here.

def _my_communities_rail(user, current=None):
    """The communities this user belongs to, listed in the left column."""
    communities = Community.objects.filter(memberships__user=user).order_by("name")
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
    first = Community.objects.filter(memberships__user=request.user).order_by("name").first()
    if first:
        return redirect("communities:detail", slug=first.slug)
    return _page(request, "clubs/community.html", "Community", "community", groups=[], community=None)


@require_GET
def detail(request, slug):
    community = get_object_or_404(Community, slug=slug)
    return _page(request, "clubs/community.html", "Community", "community",
                 groups=_my_communities_rail(request.user, current=community),
                 community=community,
                 member_count=community.memberships.count(),
                 is_member=community.memberships.filter(user=request.user).exists(),
                 is_manager=community.is_manager(request.user))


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
        messages.error(request, "Transfer the manager role before leaving the community.")
        return redirect("communities:detail", slug=community.slug)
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
            CommunityMembership.objects.create(community=community, user=request.user)
        messages.success(request, f"You created {community.name}. You're its manager.")
        return redirect("communities:detail", slug=community.slug)
    return _page(request, "clubs/community_create.html", "Create Community", "community", form=form)

@require_http_methods(["GET", "POST"])
def edit(request, slug):
    """The manager can change the community's name, description and logo."""
    community = get_object_or_404(Community, slug=slug)
    if not community.is_manager(request.user):
        messages.error(request, "Only the community's manager can edit it.")
        return redirect("communities:detail", slug=community.slug)
    form = CommunityEditForm(request.POST or None, request.FILES or None,
                             instance=Community.objects.get(pk=community.pk))
    if request.method == "POST" and form.is_valid():
        form.save()
        messages.success(request, "Your changes were saved.")
        return redirect("communities:detail", slug=community.slug)
    return _page(request, "clubs/community_edit.html", "Edit Community", "community",
                 form=form, community=community)