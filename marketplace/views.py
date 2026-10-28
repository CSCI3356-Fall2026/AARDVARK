from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import ValidationError
from django.core.paginator import Paginator
from django.db import transaction
from django.db.models import Q
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_GET, require_POST, require_http_methods

from . import messaging
from .forms import BrowseForm, ListingForm, MessageForm
from .models import Listing


def _render(request, template, **context):
    return render(request, f"marketplace/{template}", {"title": "Marketplace", "section": "marketplace", **context})


def _remove_unused_photo(name):
    if not name:
        return

    def cleanup():
        if not Listing.objects.filter(photo=name).exists():
            Listing._meta.get_field("photo").storage.delete(name)

    transaction.on_commit(cleanup)


@login_required
@require_GET
def index(request):
    form = BrowseForm(request.GET)
    listings = Listing.objects.filter(status=Listing.Status.AVAILABLE).select_related("seller")
    if form.is_valid():
        data = form.cleaned_data
        if data["q"]:
            listings = listings.filter(Q(title__icontains=data["q"]) | Q(description__icontains=data["q"]))
        if data["category"]:
            listings = listings.filter(category=data["category"])
        if data["min_price"] is not None:
            listings = listings.filter(price__gte=data["min_price"])
        if data["max_price"] is not None:
            listings = listings.filter(price__lte=data["max_price"])
        ordering = {"newest": "-created_at", "oldest": "created_at", "price_asc": "price", "price_desc": "-price"}
        listings = listings.order_by(ordering.get(data["sort"], "-created_at"), "pk")
    else:
        listings = listings.none()
    page = Paginator(listings, 12).get_page(request.GET.get("page"))
    query = request.GET.copy()
    query.pop("page", None)
    return _render(request, "index.html", form=form, page_obj=page, listings=page.object_list, query=query.urlencode())


@login_required
@require_GET
def mine(request):
    listings = Listing.objects.filter(seller=request.user).select_related("seller")
    page = Paginator(listings, 12).get_page(request.GET.get("page"))
    return _render(request, "mine.html", listings=page.object_list, page_obj=page)


@login_required
@require_GET
def detail(request, pk):
    listing = get_object_or_404(Listing.objects.select_related("seller"), pk=pk)
    return _render(request, "detail.html", listing=listing)


@login_required
@require_http_methods(["GET", "POST"])
def create(request):
    form = ListingForm(request.POST if request.method == "POST" else None, request.FILES or None)
    if request.method == "POST" and form.is_valid():
        listing = form.save(commit=False)
        listing.seller = request.user
        listing.save()
        messages.success(request, "Your listing is now available in Marketplace.")
        return redirect(listing)
    return _render(request, "create.html", form=form)


@login_required
@require_http_methods(["GET", "POST"])
def edit(request, pk):
    listing = get_object_or_404(Listing, pk=pk, seller=request.user)
    old_photo = listing.photo.name
    form = ListingForm(request.POST if request.method == "POST" else None, request.FILES or None, instance=listing)
    if request.method == "POST" and form.is_valid():
        updated = form.save(commit=False)
        # Do not overwrite seller/status if another request marked the item sold.
        updated.save(update_fields=["title", "price", "category", "description", "photo", "updated_at"])
        if old_photo != updated.photo.name:
            _remove_unused_photo(old_photo)
        messages.success(request, "Your listing has been updated.")
        return redirect(listing)
    return _render(request, "create.html", form=form, listing=listing, editing=True)


@login_required
@require_http_methods(["GET", "POST"])
def delete(request, pk):
    listing = get_object_or_404(Listing, pk=pk, seller=request.user)
    if request.method == "POST":
        old_photo = listing.photo.name
        with transaction.atomic():
            listing.conversations.update(listing_title=listing.title, listing_price=listing.price)
            listing.delete()
            _remove_unused_photo(old_photo)
        messages.success(request, "Your listing was deleted. Existing conversations are still available.")
        return redirect("marketplace:mine")
    return _render(request, "confirm_delete.html", listing=listing)


@login_required
@require_POST
def mark_sold(request, pk):
    listing = get_object_or_404(Listing, pk=pk, seller=request.user)
    # Update only status, so a concurrent edit cannot overwrite unrelated fields.
    Listing.objects.filter(pk=listing.pk, seller=request.user).update(status=Listing.Status.SOLD, updated_at=timezone.now())
    messages.success(request, "Listing marked as sold. Your conversations are preserved.")
    return redirect(listing)


@login_required
@require_POST
def contact(request, pk):
    try:
        conversation = messaging.contact_listing(listing_id=pk, buyer=request.user)
    except ValidationError as exc:
        messages.error(request, exc.messages[0])
        return redirect("marketplace:detail", pk=pk)
    return redirect(conversation)


@login_required
@require_GET
def inbox(request):
    return _render(request, "inbox.html", title="Messages", section="messages", conversations=messaging.conversations_for(request.user))


@login_required
@require_http_methods(["GET", "POST"])
def conversation(request, pk):
    thread = get_object_or_404(messaging.conversations_for(request.user), pk=pk)
    form = MessageForm(request.POST if request.method == "POST" else None)
    if request.method == "POST" and form.is_valid():
        messaging.send_message(conversation=thread, sender=request.user, body=form.cleaned_data["body"])
        return redirect(thread)
    messaging.mark_read(conversation=thread, user=request.user)
    return _render(request, "conversation.html", title=thread.title, section="messages", conversation=thread, thread_messages=thread.messages.select_related("sender"), form=form)
