"""GET-only prototype pages; feature templates keep stable, feature-owned paths."""
from django.contrib.auth.decorators import login_not_required
from django.shortcuts import redirect, render
from datetime import timedelta

from django.utils import timezone
from django.views.decorators.http import require_GET
from . import sample_data as samples
from marketplace.models import Listing
from events.models import Event
from news.models import Article
from lostfound.models import FoundItem


# Apps in the dock; "place" is the building each one sits on in the home campus map.
DOCK_APPS = [
    {"key": "home", "label": "Home", "url": "home"},
    {"key": "search", "label": "Search", "url": "search", "place": "The Res"},
    {"key": "clubs", "label": "Clubs", "url": "clubs:index", "place": "The Quad"},
    {"key": "community", "label": "Community", "url": "communities:index", "place": "Brighton Campus"},
    {"key": "connections", "label": "Connections", "url": "connections:index", "place": "Newton Campus"},
    {"key": "messages", "label": "Messages", "url": "messaging:inbox", "place": "Brookline Campus"},
    {"key": "events", "label": "Events", "url": "events:index", "place": "Conte Forum"},
    {"key": "marketplace", "label": "Marketplace", "url": "marketplace:index", "place": "The Mods"},
    {"key": "news", "label": "News", "url": "news:index", "place": "McElroy"},
    {"key": "hunt", "label": "Campus Hunt", "url": "geocache:play"},
    {"key": "lostfound", "label": "Lost & Found", "url": "lostfound:index"},
]


def _page(request, template, title, section, **context):
    return render(request, template, {"title": title, "section": section, **context})


@login_not_required
@require_GET
def landing(request):
    if request.user.is_authenticated:
        return redirect("home")
    return _page(request, "accounts/landing.html", "Welcome", "landing")


def _signed_in_profile(user):
    """Sample profile details with the signed-in student's real name and email."""
    return {**samples.PROFILE, "name": user.get_full_name() or user.email, "email": user.email}


@require_GET
def profile(request):
    return _page(request, "accounts/profile.html", "Profile", "profile", profile=_signed_in_profile(request.user))


@require_GET
def profile_edit(request):
    return _page(request, "accounts/profile_edit.html", "Edit Profile", "profile", profile=_signed_in_profile(request.user))


# Events closer than this (in % of map width) share one pin showing their count.
PIN_MERGE_DISTANCE = 3.5


def _cluster_pins(events):
    """Greedy-merge nearby events into pins: [{"x", "y", "events": [...]}], centred on their members."""
    pins = []
    for event in events:
        for pin in pins:
            if ((pin["x"] - event["x"]) ** 2 + (pin["y"] - event["y"]) ** 2) ** 0.5 < PIN_MERGE_DISTANCE:
                pin["events"].append(event)
                pin["x"] = sum(e["x"] for e in pin["events"]) / len(pin["events"])
                pin["y"] = sum(e["y"] for e in pin["events"]) / len(pin["events"])
                break
        else:
            pins.append({"x": event["x"], "y": event["y"], "events": [event]})
    return pins


def _profile_line(user):
    """"Class of 2027 · Computer Science · Minor in Economics" from the student's own profile."""
    profile = getattr(user, "profile", None)
    if profile is None:
        return ""
    parts = [f"Class of {profile.class_year}"] if profile.class_year else []
    parts += [major.name for major in profile.majors.all()]
    minors = [minor.name for minor in profile.minors.all()]
    if minors:
        parts.append("Minor in " + " & ".join(minors))
    return " · ".join(parts)


HOME_FEED_SIZE = 5


@require_GET
def home(request):
    from connections.views import build_suggestions  # connections imports this module, so import late

    now = timezone.now()
    available = Listing.objects.filter(status=Listing.Status.AVAILABLE)
    upcoming = Event.objects.filter(starts_at__gte=now).select_related("organizer")
    today = [{"title": e.title, "time": timezone.localtime(e.starts_at).strftime("%b %d · %I:%M %p"),
              "place": e.location, "href": e.get_absolute_url(), "x": e.map_x, "y": e.map_y}
             for e in upcoming[:20]]
    # Only events whose organizer dropped a pin go on the map; the list shows the next five either way.
    mapped = [item for item in today if item["x"] is not None]
    return _page(request, "core/home.html", "Home", "home", profile_line=_profile_line(request.user),
                 today=today[:HOME_FEED_SIZE], upcoming_count=upcoming.count(), pins=_cluster_pins(mapped),
                 news=Article.objects.all()[:HOME_FEED_SIZE],
                 marketplace_listings=available.select_related("seller").order_by("-created_at")[:HOME_FEED_SIZE],
                 suggestions=build_suggestions(request.user)[:HOME_FEED_SIZE],
                 new_listings=available.filter(created_at__gte=now - timedelta(days=1)).count())


@require_GET
def clubs(request):
    return _page(request, "clubs/index.html", "Clubs", "clubs", groups=samples.CLUBS, officers=samples.EBOARD)


@require_GET
def community(request):
    return _page(request, "clubs/community.html", "Community", "community", groups=samples.COMMUNITIES)


@require_GET
def messages(request):
    return _page(request, "messaging/inbox.html", "Messages", "messages", people=samples.CONNECTIONS[:2])


@require_GET
def message_individual(request):
    return _page(request, "messaging/individual.html", "Walter Waverly", "messages", conversation=samples.CONVERSATIONS["individual"])


@require_GET
def message_club(request):
    return _page(request, "messaging/club.html", "CS Club — Fall Hackathon", "messages", conversation=samples.CONVERSATIONS["club"])


def _matches(query, *fields):
    return any(query in (field or "").lower() for field in fields)


@require_GET
def search(request):
    """One search box across the app: real listings, students, events, news and found items, plus the sample clubs."""
    from django.contrib.auth import get_user_model
    from django.db.models import Q
    query = request.GET.get("q", "").strip()[:100]
    groups = []
    if query:
        q = query.lower()
        listings = Listing.objects.filter(status=Listing.Status.AVAILABLE).filter(
            Q(title__icontains=query) | Q(description__icontains=query)).select_related("seller")[:8]
        students = get_user_model().objects.filter(is_active=True).filter(
            Q(first_name__icontains=query) | Q(last_name__icontains=query) | Q(email__icontains=query))[:8]
        events = Event.objects.visible_to(request.user).filter(Q(title__icontains=query) | Q(description__icontains=query) | Q(location__icontains=query))[:8]
        found = FoundItem.objects.filter(status=FoundItem.Status.OPEN).filter(
            Q(title__icontains=query) | Q(description__icontains=query) | Q(location__icontains=query))[:8]
        news = Article.objects.filter(Q(title__icontains=query) | Q(summary__icontains=query) | Q(publisher__icontains=query))[:8]
        groups = [
            ("Marketplace", "marketplace", [{"title": l.title, "meta": f"${l.price:.2f} · {l.seller_name}", "href": l.get_absolute_url()} for l in listings]),
            ("Students", "communities", [{"title": u.get_full_name() or u.email, "meta": u.email, "href": f"/profile/{u.pk}/"} for u in students]),
            ("Clubs", "clubs", [{"title": c["name"], "meta": "Club", "url": "clubs:index"} for c in samples.CLUBS if _matches(q, c["name"])]),
            ("Communities", "community", [{"title": c["name"], "meta": "Community", "url": "communities:index"} for c in samples.COMMUNITIES if _matches(q, c["name"])]),
            ("Events", "events", [{"title": e.title, "meta": e.location, "href": e.get_absolute_url()} for e in events]),
            ("News", "news", [{"title": a.title, "meta": f"{a.publisher} · {a.age}", "href": a.url} for a in news]),
            ("Lost & Found", "lostfound", [{"title": i.title, "meta": f"Found at {i.location}" + (" · at BCPD" if i.at_bcpd else ""), "href": i.get_absolute_url()} for i in found]),
        ]
        groups = [group for group in groups if group[2]]
    return _page(request, "core/search.html", "Search", "search", query=query, groups=groups,
                 total=sum(len(group[2]) for group in groups))
