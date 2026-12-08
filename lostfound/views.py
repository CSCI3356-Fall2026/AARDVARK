from django.contrib import messages
from django.core.paginator import Paginator
from django.db import IntegrityError, transaction
from django.db.models import Count, Q
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_GET, require_POST, require_http_methods

from .forms import CAMPUS_SPOTS, BrowseForm, ClaimForm, FoundItemForm, MessageForm
from .models import Claim, ClaimMessage, FoundItem
from notifications.models import Notification
from notifications.services import notify_claim_status

# How many claims one person can have waiting at once, so nobody can claim every pair of AirPods.
MAX_PENDING_CLAIMS = 3


def _render(request, template, **context):
    return render(request, f"lostfound/{template}", {"title": "Lost & Found", "section": "lostfound", "campus_spots": CAMPUS_SPOTS, **context})


def waiting_claims(user):
    """Claims on this user's posts that they haven't answered yet."""
    return Claim.objects.filter(item__finder=user, status=Claim.Status.PENDING)


def claim_blocker(item, user):
    """Why this user can't claim this item right now, or "" if they can."""
    if item.finder_id == user.pk:
        return "You posted this item."
    if item.status != FoundItem.Status.OPEN:
        return "This item has already been returned to its owner."
    if item.at_bcpd:
        return "bcpd"
    if Claim.objects.filter(claimant=user, status=Claim.Status.PENDING).count() >= MAX_PENDING_CLAIMS:
        return f"You already have {MAX_PENDING_CLAIMS} claims waiting for an answer. Withdraw one or wait for the finders to reply."
    return ""


@require_GET
def index(request):
    form = BrowseForm(request.GET)
    items = FoundItem.objects.filter(status=FoundItem.Status.OPEN).select_related("finder")
    if form.is_valid():
        data = form.cleaned_data
        if data["q"]:
            items = items.filter(Q(title__icontains=data["q"]) | Q(description__icontains=data["q"]) | Q(location__icontains=data["q"]))
        if data["category"]:
            items = items.filter(category=data["category"])
        if data["where"]:
            items = items.filter(at_bcpd=data["where"] == "bcpd")
    page = Paginator(items, 12).get_page(request.GET.get("page"))
    query = request.GET.copy()
    query.pop("page", None)
    return _render(request, "index.html", form=form, page_obj=page, items=page.object_list, query=query.urlencode(),
                   waiting=waiting_claims(request.user).count())


@require_GET
def mine(request):
    posts = (FoundItem.objects.filter(finder=request.user)
             .annotate(claim_count=Count("claims"), waiting=Count("claims", filter=Q(claims__status=Claim.Status.PENDING))))
    claims = Claim.objects.filter(claimant=request.user).select_related("item")
    return _render(request, "mine.html", posts=posts, claims=claims)


@require_GET
def detail(request, pk):
    item = get_object_or_404(FoundItem.objects.select_related("finder"), pk=pk)
    context = {"item": item}
    if item.finder_id == request.user.pk:
        # Every claim in full, side by side, so the finder can compare them. Open ones first, oldest first.
        claims = _with_history(item.claims.select_related("claimant").annotate(message_count=Count("messages")).order_by("created_at", "pk"))
        context["claims"] = sorted(claims, key=lambda c: c.status != Claim.Status.PENDING)
    else:
        context["my_claim"] = item.claims.filter(claimant=request.user).first()
        context["blocker"] = "" if context["my_claim"] else claim_blocker(item, request.user)
    return _render(request, "detail.html", **context)


def _with_history(claims):
    """Attach how many times each claimant has been told "not yours" on other posts."""
    claims = list(claims)
    declined = dict(Claim.objects.filter(claimant__in=[c.claimant_id for c in claims], status=Claim.Status.DECLINED)
                    .values_list("claimant").annotate(n=Count("pk")))
    for claim in claims:
        claim.declined_before = declined.get(claim.claimant_id, 0) - (claim.status == Claim.Status.DECLINED)
    return claims


@require_http_methods(["GET", "POST"])
def create(request):
    form = FoundItemForm(request.POST if request.method == "POST" else None, request.FILES or None)
    if request.method == "POST" and form.is_valid():
        item = form.save(commit=False)
        item.finder = request.user
        with transaction.atomic():
            item.save()
        messages.success(request, "Thanks for posting! You'll see claims on this page and under My Posts & Claims.")
        return redirect(item)
    return _render(request, "form.html", form=form)


@require_http_methods(["GET", "POST"])
def edit(request, pk):
    item = get_object_or_404(FoundItem, pk=pk, finder=request.user)
    form = FoundItemForm(request.POST if request.method == "POST" else None, request.FILES or None, instance=item)
    if request.method == "POST" and form.is_valid():
        with transaction.atomic():
            form.save()
        messages.success(request, "Your post has been updated.")
        return redirect(item)
    return _render(request, "form.html", form=form, item=item, editing=True)


@require_http_methods(["GET", "POST"])
def delete(request, pk):
    item = get_object_or_404(FoundItem, pk=pk, finder=request.user)
    if request.method == "POST":
        with transaction.atomic():
            item.delete()
        messages.success(request, "Your post was deleted.")
        return redirect("lostfound:mine")
    return _render(request, "confirm_delete.html", item=item)


@require_http_methods(["GET", "POST"])
def claim(request, pk):
    item = get_object_or_404(FoundItem.objects.select_related("finder"), pk=pk)
    existing = item.claims.filter(claimant=request.user).first()
    if existing:
        return redirect(existing)
    blocker = claim_blocker(item, request.user)
    if blocker:
        return redirect(item)
    form = ClaimForm(request.POST if request.method == "POST" else None, item=item)
    if request.method == "POST" and form.is_valid():
        new_claim = form.save(commit=False)
        new_claim.item, new_claim.claimant = item, request.user
        try:
            with transaction.atomic():
                new_claim.save()
        except IntegrityError:  # Double-submitted the form.
            return redirect(item.claims.get(claimant=request.user))
        messages.success(request, f"Claim sent. {item.finder_name} will compare your answers with what they found.")
        return redirect(new_claim)
    return _render(request, "claim_form.html", item=item, form=form)


def _claim_for(request, pk):
    """A claim only its claimant and the item's finder can open."""
    return get_object_or_404(Claim.objects.select_related("item", "item__finder", "claimant")
                             .filter(Q(claimant=request.user) | Q(item__finder=request.user)), pk=pk)


@require_http_methods(["GET", "POST"])
def claim_detail(request, pk):
    claim = _claim_for(request, pk)
    Notification.objects.filter(recipient=request.user, claim=claim).update(read=True)
    is_finder = claim.item.finder_id == request.user.pk
    form = MessageForm(request.POST if request.method == "POST" else None)
    if request.method == "POST":
        if not claim.can_chat:
            messages.error(request, "This claim is closed, so new messages can't be sent.")
            return redirect(claim)
        if form.is_valid():
            ClaimMessage.objects.create(claim=claim, sender=request.user, body=form.cleaned_data["body"])
            return redirect(claim)
    if is_finder:
        claim = _with_history([claim])[0]
    return _render(request, "claim.html", claim=claim, item=claim.item, is_finder=is_finder, form=form,
                   thread=claim.messages.select_related("sender"))


@require_POST
def approve(request, pk):
    claim = get_object_or_404(Claim, pk=pk, item__finder=request.user)
    with transaction.atomic():
        item = FoundItem.objects.select_for_update().get(pk=claim.item_id)
        claim.refresh_from_db()
        if claim.status != Claim.Status.PENDING or item.status != FoundItem.Status.OPEN:
            messages.error(request, "This claim can't be approved any more.")
            return redirect(claim)
        now = timezone.now()
        Claim.objects.filter(pk=claim.pk).update(status=Claim.Status.APPROVED, decided_at=now)
        other_claims = list(item.claims.filter(status=Claim.Status.PENDING).exclude(pk=claim.pk))
        item.claims.filter(status=Claim.Status.PENDING).update(status=Claim.Status.CLOSED, decided_at=now)
        notify_claim_status(claim, request.user)
        for other in other_claims:
            notify_claim_status(other, request.user)
        item.status = FoundItem.Status.RETURNED
        item.save(update_fields=["status", "updated_at"])
    messages.success(request, f"Approved. Your post is taken down and other claims are closed. Use the chat below to plan the handoff with {claim.claimant_name}.")
    return redirect(claim)


@require_POST
def decline(request, pk):
    updated = Claim.objects.filter(pk=pk, item__finder=request.user, status=Claim.Status.PENDING).update(
        status=Claim.Status.DECLINED, decided_at=timezone.now())
    claim = get_object_or_404(Claim, pk=pk, item__finder=request.user)
    if updated:
        notify_claim_status(claim, request.user)
        messages.success(request, f"Declined {claim.claimant_name}'s claim. The item stays posted for its real owner.")
    return redirect(claim.item)  # Back to the other claims.


@require_POST
def withdraw(request, pk):
    updated = Claim.objects.filter(pk=pk, claimant=request.user, status=Claim.Status.PENDING).update(
        status=Claim.Status.WITHDRAWN, decided_at=timezone.now())
    if updated:
        notify_claim_status(get_object_or_404(Claim.objects.select_related("item"), pk=pk, claimant=request.user), request.user)
        messages.success(request, "Claim withdrawn.")
    return redirect("lostfound:claim", pk=pk)
