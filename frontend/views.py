from accounts.discovery import completed_students
from accounts.templatetags.profile_tags import initials
"""GET-only prototype pages; feature templates keep stable, feature-owned paths."""
from django.contrib.auth.decorators import login_not_required
from django.shortcuts import redirect, render
from datetime import timedelta

from django.contrib.auth import get_user_model
from django.db.models import Count, Q
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_GET
from accounts.models import Profile
from clubs.models import Club, ClubMembership
from communities.models import Community, CommunityMembership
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
    upcoming = Event.objects.visible_to(request.user).filter(starts_at__gte=now).select_related("organizer")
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

SEARCH_ALL_LIMIT = 6
SEARCH_TYPE_LIMIT = 30


def _text_match(query, *fields):
    """Any of these fields contains the search, ignoring capitalization."""
    match = Q()
    for field in fields:
        match |= Q(**{f"{field}__icontains": query})
    return match


def _search_students(query):
    """Every word must match the student's name, a major, minor or interest, class year or school."""
    people = completed_students()
    for word in query.split()[:5]:
        lowered = word.lower()
        match = _text_match(word, "first_name", "last_name", "profile__majors__name",
                            "profile__minors__name", "profile__interests__name")
        if "@" in word:
            match |= Q(email__icontains=word)
        if word.isdigit() and len(word) == 4:
            match |= Q(profile__class_year=int(word))
        schools = [value for value, label in Profile.School.choices
                   if lowered == value or (len(lowered) >= 4 and lowered in label.lower())]
        if schools:
            match |= Q(profile__school__in=schools)
        people = people.filter(match)
    return (people.distinct().select_related("profile")
            .prefetch_related("profile__majors", "profile__minors").order_by("first_name", "last_name"))


def _search_querysets(user, query):
    """(key, label, icon, matching results) for each type, in the order they appear."""
    now = timezone.now()
    return [
        ("students", "Students", "communities", _search_students(query)),
        ("clubs", "Clubs", "clubs", Club.objects.published().filter(_text_match(query, "name", "description"))
            .annotate(member_count=Count("memberships")).order_by("name")),
        ("communities", "Communities", "community", Community.objects.filter(_text_match(query, "name", "description"))
            .annotate(member_count=Count("memberships")).order_by("name")),
        ("events", "Events", "events", Event.objects.visible_to(user).filter(starts_at__gte=now)
            .filter(_text_match(query, "title", "description", "location")).order_by("starts_at", "pk")),
        ("marketplace", "Marketplace", "marketplace", Listing.objects.filter(status=Listing.Status.AVAILABLE)
            .filter(_text_match(query, "title", "description")).select_related("seller")),
        ("lostfound", "Lost & Found", "lostfound", FoundItem.objects.filter(status=FoundItem.Status.OPEN)
            .filter(_text_match(query, "title", "description", "location"))),
        ("news", "News", "news", Article.objects.filter(_text_match(query, "title", "summary", "publisher"))),
    ]


def _search_card(key, obj, mine):
    """How one result is shown: title, detail line, picture, link and tags."""
    if key == "students":
        profile = getattr(obj, "profile", None)
        return {"title": obj.get_full_name() or obj.email, "initials": initials(obj), "meta": _profile_line(obj),
                "image": profile.photo.url if profile and profile.photo else "", "href": f"/profile/{obj.pk}/"}
    if key in ("clubs", "communities"):
        url_name = "clubs:detail" if key == "clubs" else "communities:detail"
        noun = "member" if key == "clubs" else "BC student"
        return {"title": obj.name, "meta": f"{obj.member_count} {noun}{'' if obj.member_count == 1 else 's'}",
                "image": obj.logo.url if obj.logo else "", "href": reverse(url_name, args=[obj.slug]),
                "tags": ["Owner"] if obj.pk in mine.get("owned_" + key, set()) else ["Member"] if obj.pk in mine[key] else []}
    if key == "events":
        when = timezone.localtime(obj.starts_at).strftime("%a, %b %d · %I:%M %p")
        return {"title": obj.title, "meta": f"{when} · {obj.location}", "image": obj.photo.url if obj.photo else "",
                "href": obj.get_absolute_url(), "tags": ["Members only"] if obj.members_only else []}
    if key == "marketplace":
        return {"title": obj.title, "meta": f"{obj.seller_name} · {obj.get_category_display()}",
                "image": obj.photo.url if obj.photo else "", "href": obj.get_absolute_url(),
                "tags": [f"${obj.price:.2f}"]}
    if key == "lostfound":
        return {"title": obj.title, "meta": f"Found at {obj.location} · {obj.found_on.strftime('%b %d')}",
                "image": obj.photo.url if obj.photo else "", "href": obj.get_absolute_url(),
                "tags": ["At BCPD"] if obj.at_bcpd else []}
    return {"title": obj.title, "meta": f"{obj.publisher} · {obj.age}", "href": obj.url, "external": True}


@require_GET
def search(request):
    """One search box across BC Social, grouped by type, with a tab for each type."""
    query = request.GET.get("q", "").strip()[:100]
    find_connection = request.GET.get("scope") == "connections"
    active_type = request.GET.get("type", "all")
    groups = []
    if query:
        mine = {
            "owned_clubs": set(Club.objects.filter(manager=request.user).values_list("pk", flat=True)),
            "owned_communities": set(Community.objects.filter(manager=request.user).values_list("pk", flat=True)),
            "clubs": set(ClubMembership.objects.filter(user=request.user).values_list("club_id", flat=True)),
            "communities": set(CommunityMembership.objects.filter(user=request.user).values_list("community_id", flat=True)),
        }
        sources = [("students", "Students", "communities", _search_students(query).exclude(pk=request.user.pk))] if find_connection else _search_querysets(request.user, query)
        for key, label, icon, results in sources:
            count = results.count()
            if count:
                groups.append({"key": key, "label": label, "icon": icon, "count": count, "results": results})
        if active_type not in {group["key"] for group in groups}:
            active_type = "all"
        for group in groups:
            if find_connection:
                limit = SEARCH_TYPE_LIMIT
            elif active_type == "all":
                limit = SEARCH_ALL_LIMIT
            elif group["key"] == active_type:
                limit = SEARCH_TYPE_LIMIT
            else:
                limit = 0
            group["items"] = [_search_card(group["key"], obj, mine) for obj in group.pop("results")[:limit]]
            group["more"] = active_type == "all" and group["count"] > limit
            group["truncated"] = (find_connection or group["key"] == active_type) and group["count"] > limit
    return _page(request, "core/search.html", "Search", "search", query=query, groups=groups,
                 find_connection=find_connection, active_type=active_type, total=sum(group["count"] for group in groups))
