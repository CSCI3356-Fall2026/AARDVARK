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
from django.utils import timezone
from .forms import ClubApplicationForm, ClubForm
from .models import Club, ClubMembership, ClubRole, ClubJoinRequest
from events.models import Event
from messaging.models import Conversation
from notifications.services import notify

User = get_user_model()
# Create your views here.
def _display_name(user):
    return user.get_full_name() or user.email or user.get_username()

def _my_clubs_rail(user, current=None):
    """The list of clubs this user is a part of."""
    clubs = Club.objects.published().filter(Q(memberships__user=user) | Q(manager=user)).distinct().order_by("name")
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
    club = get_object_or_404(Club.objects.published(), slug=slug)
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
    first = Club.objects.published().filter(Q(memberships__user=request.user) | Q(manager=request.user)).distinct().order_by("name").first()
    if first:
        return redirect("clubs:detail", slug=first.slug)
    return _page(request, "clubs/index.html", "Clubs", "clubs", groups=[], club=None,
                 pending_review_count=_pending_review_count(request.user),
                 officer_requests=_officer_requests(request.user))
@require_GET
def detail(request, slug):
    club = get_object_or_404(Club, slug=slug)
    if not club.can_view(request.user):
        raise Http404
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
                 roster=club.memberships.filter(user_id__in=completed_students().values("pk")).select_related("user__profile", "role"),
                 is_member=is_member,
                 join_request=club.join_requests.filter(student=request.user).first(),
                 can_manage_members=(club.is_manager(request.user) or club.memberships.filter(user=request.user, is_admin=True).exists()), is_manager=club.is_manager(request.user),
                 upcoming_events=Event.objects.visible_to(request.user).filter(club=club).select_related("club", "organizer").annotate(attendee_count=Count("rsvps", distinct=True)).upcoming(),
                 pending_review_count=_pending_review_count(request.user),
                 officer_requests=_officer_requests(request.user))

@require_POST
def leave(request, slug):
    club = get_object_or_404(Club.objects.published(), slug=slug)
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
    clubs = Club.objects.published().annotate(member_count=Count("memberships")).order_by("name")
    if query:
        clubs = clubs.filter(Q(name__icontains=query) | Q(description__icontains=query))
    category = request.GET.get("category", "")
    if category not in Club.Category.values:
        category = ""
    if category:
        clubs = clubs.filter(category=category)
    pending_ids = set(ClubJoinRequest.objects.filter(student=request.user, status="pending").values_list("club_id", flat=True))
    my_club_ids = set(
        ClubMembership.objects.filter(user=request.user).values_list("club_id", flat=True)
    )
    return _page(request, "clubs/browse.html", "Browse Clubs", "clubs",
                 clubs=clubs, query=query, my_club_ids=my_club_ids, category=category, categories=Club.Category.choices, pending_ids=pending_ids)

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
    return _page(request, "clubs/manage.html", f"Manage {club.name}", "clubs", club=club, query=query, results=results, memberships=memberships, roles=roles, transfer_choices=transfer_choices,
                 join_requests=club.join_requests.filter(status="pending", student_id__in=completed_students().values("pk")).select_related("student"))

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
    club = get_object_or_404(Club, slug=slug)
    if not club.is_manager(request.user) and not (club.is_published and club.memberships.filter(user=request.user, is_admin=True).exists()):
        raise PermissionDenied
    if request.method == "POST":
        form = ClubForm(request.POST, request.FILES, instance=club)
        if form.is_valid():
            with transaction.atomic():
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
    club = get_object_or_404(Club.objects.published(), slug=slug)
    is_member = club.memberships.filter(user=request.user).exists()
    if not (is_member or club.is_manager(request.user)):
        messages.error(request, "Only club members can use the club's group chat.")
        return redirect("clubs:index")
    chat, _ = Conversation.objects.get_or_create(
        club=club, defaults={"kind": "clubs", "name": club.name})
    return redirect(chat)

def _submit(club, user):
    """Mark an application as submitted for review."""
    club.status = Club.Status.PENDING
    club.applicant = user
    club.manager = None
    club.submitted_at = timezone.now()
    club.review_note = ""
    club.officer_status = Club.OfficerStatus.WAITING if club.officer_email else Club.OfficerStatus.NONE
    club.save()
    if club.officer_email:
        officer = User.objects.filter(email__iexact=club.officer_email, is_active=True).first()
        if officer:
            notify(officer.pk, user.pk, "club", f"club-officer:{club.pk}", club=club)
    for staff_id in User.objects.filter(is_staff=True, is_active=True).values_list("pk", flat=True):
        notify(staff_id, user.pk, "club", f"club-review:{club.pk}", club=club)


def _has_pending(user):
    return Club.objects.filter(applicant=user, status=Club.Status.PENDING).exists()


@require_http_methods(["GET", "POST"])
def apply(request):
    if _has_pending(request.user):
        messages.info(request, "You already have an application under review. You can submit another once it's decided.")
        return redirect("clubs:applications")
    form = ClubApplicationForm(request.POST or None, request.FILES or None, user=request.user)
    if request.method == "POST" and form.is_valid():
        club = form.save(commit=False)
        _submit(club, request.user)
        messages.success(request, f"Your application for {club.name} was submitted for review.")
        return redirect("clubs:applications")
    return _page(request, "clubs/apply.html", "Register a Club", "clubs", form=form, club=None)


@require_GET
def applications(request):
    apps = Club.objects.filter(applicant=request.user).order_by("-submitted_at")
    return _page(request, "clubs/applications.html", "My Club Applications", "clubs", applications=apps)


@require_http_methods(["GET", "POST"])
def reapply(request, slug):
    club = get_object_or_404(Club, slug=slug, applicant=request.user, status=Club.Status.REJECTED)
    if _has_pending(request.user):
        messages.info(request, "You already have an application under review.")
        return redirect("clubs:applications")
    form = ClubApplicationForm(request.POST or None, request.FILES or None,
                               instance=Club.objects.get(pk=club.pk), user=request.user)
    if request.method == "POST" and form.is_valid():
        _submit(form.save(commit=False), request.user)
        messages.success(request, f"Your application for {club.name} was resubmitted.")
        return redirect("clubs:applications")
    return _page(request, "clubs/apply.html", "Edit Application", "clubs", form=form, club=club)


@require_POST
def withdraw(request, slug):
    club = get_object_or_404(Club, slug=slug, applicant=request.user,
                             status__in=[Club.Status.PENDING, Club.Status.REJECTED])
    name = club.name
    if club.logo:
        club.logo.delete(save=False)
    club.delete()
    messages.success(request, f"Withdrew your application for {name}.")
    return redirect("clubs:applications")

def _staff_only(request):
    """Non-staff get an ordinary 'Page not found', so the page's existence isn't revealed."""
    if not request.user.is_staff:
        raise Http404


def _pending_review_count(user):
    return Club.objects.filter(status=Club.Status.PENDING).count() if user.is_staff else 0


@require_GET
def review(request):
    _staff_only(request)
    pending = Club.objects.filter(status=Club.Status.PENDING).select_related("applicant").order_by("submitted_at")
    return _page(request, "clubs/review.html", "Review Clubs", "clubs", pending=pending)


@require_POST
def approve(request, slug):
    _staff_only(request)
    club = get_object_or_404(Club, slug=slug, status=Club.Status.PENDING)
    if not club.applicant_id:
        messages.error(request, f"{club.name}'s applicant no longer has an account, so it can't be approved.")
        return redirect("clubs:review")
    with transaction.atomic():
        club.status = Club.Status.PUBLISHED
        club.manager = club.applicant
        club.review_note = ""
        club.reviewed_at = timezone.now()
        club.reviewed_by = request.user
        club.save()
        role, _ = ClubRole.objects.get_or_create(club=club, name=club.applicant_role or "Founder", defaults={"order": 1})
        membership, _ = ClubMembership.objects.get_or_create(club=club, user_id=club.applicant_id)
        membership.role = role
        membership.save(update_fields=["role"])
    notify(club.applicant_id, request.user.pk, "club", f"club-approved:{club.pk}", club=club)
    messages.success(request, f"Approved {club.name}. It's now live.")
    return redirect("clubs:review")


@require_POST
def reject(request, slug):
    _staff_only(request)
    club = get_object_or_404(Club, slug=slug, status=Club.Status.PENDING)
    note = request.POST.get("review_note", "").strip()[:1000]
    if not note:
        messages.error(request, "Give a reason so the applicant knows what to fix.")
        return redirect("clubs:review")
    club.status = Club.Status.REJECTED
    club.review_note = note
    club.reviewed_at = timezone.now()
    club.reviewed_by = request.user
    club.save(update_fields=["status", "review_note", "reviewed_at", "reviewed_by"])
    if club.applicant_id:
        notify(club.applicant_id, request.user.pk, "club", f"club-rejected:{club.pk}", club=club)
    messages.success(request, f"Rejected {club.name}. The applicant will see your reason.")
    return redirect("clubs:review")

def _officer_requests(user):
    """Pending applications that name this user as the second officer or advisor."""
    if not user.email:
        return Club.objects.none()
    return (Club.objects.filter(status=Club.Status.PENDING, officer_status=Club.OfficerStatus.WAITING,
                                officer_email__iexact=user.email)
            .select_related("applicant"))


@require_POST
def confirm_officer(request, slug):
    club = get_object_or_404(_officer_requests(request.user), slug=slug)
    if request.POST.get("answer") == "yes":
        club.officer_status = Club.OfficerStatus.CONFIRMED
        messages.success(request, f"Thanks. You confirmed you're involved with {club.name}.")
    else:
        club.officer_status = Club.OfficerStatus.DECLINED
        messages.info(request, f"Got it. We'll let the reviewers know you aren't involved with {club.name}.")
    club.save(update_fields=["officer_status"])
    return redirect("clubs:index")

@require_POST
@transaction.atomic
def request_join(request, slug):
    club = get_object_or_404(Club.objects.published().select_for_update(), slug=slug)
    if club.is_manager(request.user) or club.memberships.filter(user=request.user).exists():
        messages.info(request, "You are already a member of this club.")
    elif not club.manager_id:
        messages.error(request, "This club has no owner yet. Use its contact information to ask about joining.")
    else:
        join, created = ClubJoinRequest.objects.get_or_create(club=club, student=request.user)
        if created or join.status != ClubJoinRequest.Status.PENDING:
            join.status = ClubJoinRequest.Status.PENDING
            join.save(update_fields=["status", "updated_at"])
            notify(club.manager_id, request.user.pk, "club", f"club-join-request:{join.pk}", club=club, club_join_request=join)
        messages.success(request, "Your request was sent to the club owner.")
    return redirect("clubs:detail", slug=club.slug)


@require_POST
@transaction.atomic
def cancel_join(request, slug):
    club = get_object_or_404(Club.objects.published().select_for_update(), slug=slug)
    club.join_requests.filter(student=request.user, status="pending").update(status="canceled", updated_at=timezone.now())
    return redirect("clubs:detail", slug=club.slug)


@require_POST
@transaction.atomic
def review_join(request, slug, request_id):
    from django.http import HttpResponseBadRequest
    club = _get_managed_club(request, slug)
    club = Club.objects.select_for_update().get(pk=club.pk)
    if not club.is_manager(request.user):
        raise PermissionDenied
    join = get_object_or_404(ClubJoinRequest.objects.select_for_update().select_related("student"), pk=request_id, club=club)
    decision = request.POST.get("decision")
    if decision not in {"approve", "decline"}:
        return HttpResponseBadRequest("Choose approve or decline.")
    if join.status != ClubJoinRequest.Status.PENDING:
        messages.info(request, "This request has already been handled.")
    elif decision == "approve" and not completed_students().filter(pk=join.student_id).exists():
        messages.error(request, "This student must finish their profile before joining.")
    else:
        join.status = ClubJoinRequest.Status.APPROVED if decision == "approve" else ClubJoinRequest.Status.DECLINED
        join.save(update_fields=["status", "updated_at"])
        if decision == "approve":
            ClubMembership.objects.get_or_create(club=club, user=join.student)
        notify(join.student_id, request.user.pk, "club", f"club-join-result:{join.pk}", club=club, club_join_request=join)
        messages.success(request, f"Membership request {join.get_status_display().lower()}.")
    return redirect("clubs:manage", slug=club.slug)
