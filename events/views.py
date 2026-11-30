from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db.models import Count, Q
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_GET, require_http_methods, require_POST
from .forms import EventForm, EventFilterForm
from .models import Event, RSVP


def page(request, template, **context):
    return render(request, template, {"title": "Events", "section": "events", **context})


@login_required
@require_GET
def index(request):
    form = EventFilterForm(request.GET)
    events = Event.objects.visible_to(request.user).select_related("organizer", "club", "community").annotate(attendee_count=Count("rsvps"))
    if form.is_valid():
        data = form.cleaned_data
        if data.get("q"):
            events = events.filter(Q(title__icontains=data["q"]) | Q(description__icontains=data["q"]) | Q(location__icontains=data["q"]))
        if data.get("category"):
            events = events.filter(category=data["category"])
        if data.get("date_from"):
            events = events.filter(starts_at__date__gte=data["date_from"])
        if data.get("date_to"):
            events = events.filter(starts_at__date__lte=data["date_to"])
        events = events.order_by({"latest": "-starts_at", "title": "title"}.get(data.get("sort"), "starts_at"), "pk")
    else:
        events = events.none()
    return page(request, "events/index.html", events=events, filters=form)


@login_required
@require_GET
def detail(request, pk):
    event = get_object_or_404(Event.objects.visible_to(request.user).select_related("organizer", "club", "community").annotate(attendee_count=Count("rsvps")), pk=pk)
    return page(request, "events/detail.html", event=event, going=event.rsvps.filter(student=request.user).exists())


@login_required
@require_http_methods(["GET", "POST"])
def create(request):
    return edit_form(request)


@login_required
@require_http_methods(["GET", "POST"])
def edit(request, pk):
    return edit_form(request, get_object_or_404(Event, pk=pk, organizer=request.user))


def edit_form(request, event=None):
    form = EventForm(request.POST if request.method == "POST" else None, files=request.FILES if request.method == "POST" else None, instance=event, user=request.user)
    if request.method == "POST" and form.is_valid():
        saved = form.save(commit=False)
        if event is None:
            saved.organizer = request.user
        if hasattr(form, "original_upload"):
            saved.original_photo = form.original_upload
        elif form.cleaned_data.get("photo") is False:
            saved.original_photo = ""
        elif not saved.original_photo and event is not None:
            # Older covers have no separate source; preserve the best available file.
            previous = Event.objects.get(pk=event.pk)
            saved.original_photo = previous.photo.name
        saved.save()
        return redirect(saved)
    return page(request, "events/create.html", form=form, event=event)


@login_required
@require_http_methods(["GET", "POST"])
def delete(request, pk):
    event = get_object_or_404(Event, pk=pk, organizer=request.user)
    if request.method == "POST":
        event.delete()
        return redirect("events:index")
    return page(request, "events/delete.html", event=event)


@login_required
@require_POST
def rsvp(request, pk):
    event = get_object_or_404(Event.objects.visible_to(request.user), pk=pk)
    if event.starts_at > timezone.now():
        RSVP.objects.get_or_create(event=event, student=request.user)
    else:
        messages.error(request, "This event has already started.")
    return redirect(event)


@login_required
@require_POST
def cancel_rsvp(request, pk):
    event = get_object_or_404(Event.objects.visible_to(request.user), pk=pk)
    RSVP.objects.filter(event=event, student=request.user).delete()
    return redirect(event)
