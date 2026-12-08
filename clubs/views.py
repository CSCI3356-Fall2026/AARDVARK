from accounts.discovery import completed_students
from urllib.parse import urlencode

from django.contrib import messages
from django.contrib.auth import get_user_model
from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.db.models import Count, F, Q
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect
from django.urls import reverse
from django.views.decorators.http import require_GET, require_http_methods, require_POST

from frontend.views import _page
from .forms import ClubForm
from .models import Club, ClubMembership, ClubRole
from events.models import Event
from messaging.models import Conversation

User = get_user_model()
# Create your views here.
def _display_name(user):
    return user.get_full_name() or user.email or user.get_username()

def _my_clubs_rail(user, current=None):
    """The list of clubs this user is a part of."""
    clubs = Club.objects.filter(Q(memberships__user=user) | Q(manager=user)).distinct().order_by("name")
    return [
        {
            "name": club.name,
            "url": reverse("clubs:detail", args=[club.slug]),
            "image_url": club.logo.url if club.logo else "",
            "selected": current is not None and club.pk == current.pk,
        }
        for club in clubs
    ]

def _get_managed_club(request, slug):
    """The club if the current user manages it; otherwise 403 Forbidden."""
    club = get_object_or_404(Club, slug=slug)
    if not club.is_manager(request.user):
        raise PermissionDenied
    return club

def _id_from_post(request, field):
    """A numeric ID from a submitted form, or 404 if it's missing or not a number."""
    value = request.POST.get(field, "")
    if not value.isdigit():
        raise Http404
    return int(value)

def _role_from_post(request, club):
    """The chosen role for this club, or None for 'Member'."""
    if not request.POST.get("role_id"):
        return None
    return get_object_or_404(ClubRole, pk=_id_from_post(request, "role_id"), club=club)

def _manage_url(club, query=""):
    """The manage page's address, keeping the student search if there was one."""
    url = reverse("clubs:manage", args=[club.slug])
    return f"{url}?{urlencode({'q': query})}" if query else url

@require_GET
def index(request):
    """Automatically display the user's first club, or empty state if there are none."""
    first = Club.objects.filter(Q(memberships__user=request.user) | Q(manager=request.user)).distinct().order_by("name").first()
    if first:
        return redirect("clubs:detail", slug=first.slug)
    return _page(request, "clubs/index.html", "Clubs", "clubs", groups=[], club=None)

@require_GET
def detail(request, slug):
    club = get_object_or_404(Club, slug=slug)
    is_member = ClubMembership.objects.filter(club=club, user=request.user).exists()
    officers = [
        (_display_name(m.user), m.role.name)
        for m in club.memberships.filter(role__isnull=False, user_id__in=completed_students().values("pk"))
                                 .select_related("user", "role")
                                 .order_by("role__order", "role__name")
    ]
    return _page(request, "clubs/index.html", "Clubs", "clubs",
                 groups=_my_clubs_rail(request.user, current=club),
                 club=club,
                 member_count=club.memberships.count(),
                 officers=officers,
                 is_member=is_member,
                 is_manager=club.is_manager(request.user),
                 upcoming_events=Event.objects.visible_to(request.user).filter(club=club).upcoming())

@require_POST
def leave(request, slug):
    club = get_object_or_404(Club, slug=slug)
    if club.is_manager(request.user):
        messages.error(request, "Transfer ownership before leaving the club.")
        return redirect("clubs:detail", slug=club.slug)
    deleted, _ = ClubMembership.objects.filter(club=club, user=request.user).delete()
    if deleted:
        messages.success(request, f"You left {club.name}.")
    return redirect("clubs:index")

@require_GET
def browse(request):
    """Every club on campus, optionally filtered by a search term."""
    query = request.GET.get("q", "").strip()[:100]
    clubs = Club.objects.annotate(member_count=Count("memberships")).order_by("name")
    if query:
        clubs = clubs.filter(Q(name__icontains=query) | Q(description__icontains=query))
    my_club_ids = set(
        ClubMembership.objects.filter(user=request.user).values_list("club_id", flat=True)
    )
    return _page(request, "clubs/browse.html", "Browse Clubs", "clubs",
                 clubs=clubs, query=query, my_club_ids=my_club_ids)

@require_GET
def manage(request, slug):
    club = _get_managed_club(request, slug)
    query = request.GET.get("q", "").strip()[:100]
    results = []
    if len(query) >= 2:
        member_ids = club.memberships.values_list("user_id", flat=True)
        results = (
            completed_students()
            .filter(Q(first_name__icontains=query) | Q(last_name__icontains=query) | Q(email__icontains=query))
            .exclude(pk__in=member_ids)
            .order_by("first_name", "last_name", "email")[:20]
        )
    memberships = (
        club.memberships.select_related("user", "role")
        .order_by(F("role__order").asc(nulls_last=True), "user__first_name", "user__email")
    )
    roles = club.roles.annotate(holder_count=Count("memberships"))
    transfer_choices = [m for m in memberships if m.user_id != club.manager_id and m.user_id in set(completed_students().values_list("pk", flat=True))]
    return _page(request, "clubs/manage.html", f"Manage {club.name}", "clubs", club=club, query=query, results=results, memberships=memberships, roles=roles, transfer_choices=transfer_choices)

@require_POST
def add_member(request, slug):
    club = _get_managed_club(request, slug)
    student = get_object_or_404(completed_students(), pk=_id_from_post(request, "user_id"))
    role = _role_from_post(request, club)
    name = student.get_full_name() or student.email
    _, created = ClubMembership.objects.get_or_create(club=club, user=student, defaults={"role": role})
    if created:
        messages.success(request, f"Added {name} to {club.name}.")
    else:
        messages.info(request, f"{name} is already a member.")
    return redirect(_manage_url(club, request.POST.get("q", "")))

@require_POST
def set_role(request, slug, membership_id):
    club = _get_managed_club(request, slug)
    membership = get_object_or_404(ClubMembership, pk=membership_id, club=club)
    membership.role = _role_from_post(request, club)
    membership.save(update_fields=["role"])
    name = membership.user.get_full_name() or membership.user.email
    messages.success(request, f"{name} is now {membership.title}.")
    return redirect("clubs:manage", slug=club.slug)

@require_POST
def remove_member(request, slug, membership_id):
    club = _get_managed_club(request, slug)
    membership = get_object_or_404(ClubMembership, pk=membership_id, club=club)
    name = membership.user.get_full_name() or membership.user.email
    if membership.user_id == club.manager_id:
        messages.error(request, "The owner can't be removed. Transfer ownership first.")
    else:
        membership.delete()
        messages.success(request, f"Removed {name} from {club.name}.")
    return redirect("clubs:manage", slug=club.slug)

@require_POST
def add_role(request, slug):
    club = _get_managed_club(request, slug)
    name = " ".join(request.POST.get("name", "").split())[:60]
    order = request.POST.get("order", "")
    order = int(order) if order.isdigit() else 0
    if not name:
        messages.error(request, "Give the new role a name.")
    elif club.roles.filter(name__iexact=name).exists():
        messages.error(request, f"{club.name} already has a role called {name}.")
    else:
        ClubRole.objects.create(club=club, name=name, order=order)
        messages.success(request, f"Added the {name} role.")
    return redirect("clubs:manage", slug=club.slug)

@require_POST
def delete_role(request, slug, role_id):
    club = _get_managed_club(request, slug)
    role = get_object_or_404(ClubRole, pk=role_id, club=club)
    role_name = role.name
    role.delete()
    messages.success(request, f"Deleted the {role_name} role. Anyone who held it is now a member.")
    return redirect("clubs:manage", slug=club.slug)

@require_http_methods(["GET", "POST"])
def edit(request, slug):
    club = _get_managed_club(request, slug)
    if request.method == "POST":
        form = ClubForm(request.POST, request.FILES, instance=club)
        if form.is_valid():
            form.save()
            messages.success(request, "Club details saved.")
            return redirect("clubs:detail", slug=club.slug)
        # Errors: reload the saved club so the page shows its real current logo
        club.refresh_from_db()
    else:
        form = ClubForm(instance=club)
    return _page(request, "clubs/edit.html", f"Edit {club.name}", "clubs", club=club, form=form)

@require_POST
def transfer(request, slug):
    club = _get_managed_club(request, slug)
    new_membership = get_object_or_404(
        ClubMembership.objects.select_related("user"),
        pk=_id_from_post(request, "membership_id"),
        club=club, user_id__in=completed_students().values("pk"),
    )
    if new_membership.user_id == club.manager_id:
        messages.error(request, "You're already the owner. Choose another member.")
        return redirect("clubs:manage", slug=club.slug)

    new_name = new_membership.user.get_full_name() or new_membership.user.email
    leaving = request.POST.get("leave") == "yes"

    with transaction.atomic():
        club.manager = new_membership.user
        club.save(update_fields=["manager"])
        if leaving:
            ClubMembership.objects.filter(club=club, user=request.user).delete()

    if leaving:
        messages.success(request, f"{new_name} is now the owner of {club.name}, and you've left the club.")
        return redirect("clubs:index")
    messages.success(request, f"{new_name} is now the owner of {club.name}.")
    return redirect("clubs:detail", slug=club.slug)

@require_GET
def group_chat(request, slug):
    """Open this club's group chat in Messages, creating it the first time."""
    club = get_object_or_404(Club, slug=slug)
    is_member = club.memberships.filter(user=request.user).exists()
    if not (is_member or club.is_manager(request.user)):
        messages.error(request, "Only club members can use the club's group chat.")
        return redirect("clubs:index")
    chat, _ = Conversation.objects.get_or_create(
        club=club, defaults={"kind": "clubs", "name": club.name})
    return redirect(chat)