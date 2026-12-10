from datetime import timedelta
import calendar
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db import transaction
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
    filter_data = request.GET.copy()
    # Keep old bookmarked date-range URLs working. Explicit date presets replace
    # a previous custom range instead of silently combining both filters.
    if "when" not in filter_data and (filter_data.get("date_from") or filter_data.get("date_to")):
        filter_data["when"] = "custom"
    if filter_data.get("when") != "custom":
        filter_data.pop("date_from", None)
        filter_data.pop("date_to", None)
    if filter_data.get("sort") == "title":
        filter_data["sort"] = "soonest"
    form = EventFilterForm(filter_data)
    tab = request.GET.get("tab", "all")
    if tab not in {"all", "my", "past"}:
        tab = "all"
    events = Event.objects.visible_to(request.user).select_related("organizer", "club", "community").annotate(attendee_count=Count("rsvps", distinct=True))
    if tab == "past":
        events = events.filter(starts_at__lte=timezone.now())
    elif tab == "my":
        events = events.filter(Q(organizer=request.user) | Q(rsvps__student=request.user)).distinct()
    else:
        events = events.filter(starts_at__gt=timezone.now())
    if form.is_valid():
        data = form.cleaned_data
        if data.get("community"):
            events = events.filter(community=data["community"])
        for term in data.get("q", "").split():
            events = events.filter(Q(title__icontains=term) | Q(description__icontains=term) | Q(location__icontains=term) | Q(organizer__first_name__icontains=term) | Q(organizer__last_name__icontains=term) | Q(organizer__username__icontains=term) | Q(club__name__icontains=term) | Q(community__name__icontains=term))
        if data.get("category"):
            events = events.filter(category=data["category"])
        today = timezone.localdate()
        if data.get("when") == "today":
            events = events.filter(starts_at__date=today)
        elif data.get("when") == "week":
            events = events.filter(starts_at__date__range=(today, today + timedelta(days=6)))
        elif data.get("when") == "month":
            last_day = today.replace(day=calendar.monthrange(today.year, today.month)[1])
            events = events.filter(starts_at__date__range=(today.replace(day=1), last_day))
        if data.get("date_from"):
            events = events.filter(starts_at__date__gte=data["date_from"])
        if data.get("date_to"):
            events = events.filter(starts_at__date__lte=data["date_to"])
        events = events.order_by("-starts_at" if data.get("sort") == "latest" else "starts_at", "pk")
    else:
        events = events.none()
    return page(request, "events/index.html", events=events, filters=form, event_tab=tab,
                event_tabs=[("all", "All"), ("my", "My events"), ("past", "Past events")],
                events_heading={"all": "Upcoming events", "my": "My events", "past": "Past events"}[tab],
                show_custom_dates=filter_data.get("when") == "custom")


@login_required
@require_GET
def detail(request, pk):
    event = get_object_or_404(Event.objects.visible_to(request.user).select_related("organizer__profile", "club", "community").annotate(attendee_count=Count("rsvps")), pk=pk)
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
    if event is None and request.method == "GET" and request.GET.get("host") in form._hosts:
        form.initial["host"] = request.GET["host"]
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
        with transaction.atomic():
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
