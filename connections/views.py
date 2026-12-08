from accounts.discovery import completed_students
from django.contrib import messages 
from django.contrib.auth import get_user_model
from django.db import IntegrityError, transaction
from django.db.models import Q
from django.shortcuts import get_object_or_404, redirect
from django.utils import timezone
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.http import require_GET, require_POST

from accounts.views import display_name
from frontend.views import _page
from .models import Connection, DismissedSuggestion

User = get_user_model()

TABS = ["connections", "received", "sent"]
SUGGESTION_LIMIT = 5


def profile_of(user):
    # Accounts
    
    return getattr(user, "profile", None)

def majors_of(user):
    # Majors
    profile = profile_of(user)
    return [major.name for major in profile.majors.all()] if profile else[]

def interests_of(user):
    # interest tags
    profile = profile_of(user)
    return [tag.name for tag in profile.interests.all()] if profile else[]

def class_year_of(user):
    # class yr
    profile = profile_of(user)
    return str(profile.class_year) if profile and profile.class_year else ""

def photo_url_of(user):
    # Profile photo url
    profile = profile_of(user)
    return profile.photo.url if profile and profile.photo else ""

def search_rank(user, query):
    # 0 = name, 1 = major, 2 = class yr, none = no match
    
    query = query.lower()
    
    if query in display_name(user).lower() or query in (user.email or "").lower():
        return 0
    if any(query in major.lower() for major in majors_of(user)):
        return 1
    year = class_year_of(user)
    if year and (query in year or query.lstrip("'") == year[-2:]):
        return 2
    return None

def connections_of(user):
    # Connection Row
    return Connection.objects.filter(
        Q(from_user=user) | Q(to_user=user), status=Connection.Accepted)
        
        
def build_rows(me, tab):
    # database into dicts
    
    if tab == "received":
        queryset = Connection.objects.filter(to_user=me, status = Connection.Pending)
    elif tab == "sent":
        queryset = Connection.objects.filter(from_user=me, status = Connection.Pending)
    else:
        queryset = connections_of(me)
        
    queryset = queryset.select_related(
        "from_user__profile", "to_user__profile").prefetch_related(
        "from_user__profile__majors", "to_user__profile__majors")
        
    rows = []
    
    for connection in queryset:
        person = connection.other_user(me)
        rows.append({
            "connection": connection,
            "person": person,
            "name": display_name(person),
            "year": class_year_of(person),
            "majors": majors_of(person),
            "photo_url": photo_url_of(person),
            "date": connection.time_accepted if tab == "connections" else connection.time_sent,
        })    
    return rows

def filter_and_sort(rows, query, sort):
    # search box + filter
    
    if query:
        ranked = []
        for row in rows:
            rank = search_rank(row["person"], query) if profile_of(row["person"]) and profile_of(row["person"]).is_complete else None
            if rank is not None:
                ranked.append((rank,row))
                
        ranked.sort(key=lambda pair: (pair[0], pair[1]["name"].lower()))
        return [row for _, row in ranked]
    
    if sort == "recent":
        return sorted(rows, key=lambda row: row["date"] or timezone.now(), reverse=True)
    return sorted(rows, key = lambda row: row["name"].lower())


def build_suggestions(me):
    # ranked by mutual connections, majors, shared interests

    linked_ids = set()
    for from_id, to_id in Connection.objects.filter(
        Q(from_user=me) | Q(to_user = me)).values_list("from_user_id", "to_user_id"):
        linked_ids.update([from_id, to_id])
    my_connection_ids = set()
    for from_id, to_id in connections_of(me).values_list("from_user_id", "to_user_id"):
        my_connection_ids.add(to_id if from_id == me.id else from_id)
    dismissed_ids = set(DismissedSuggestion.objects.filter(user=me)
        .values_list("dismissed_user_id", flat=True))
    
    mutual_counts = {}
    for from_id, to_id in Connection.objects.filter(status = Connection.Accepted).filter(
        Q(from_user_id__in = my_connection_ids) | Q(to_user_id__in = my_connection_ids)
).values_list("from_user_id", "to_user_id"):
        for friend, candidate in ((from_id, to_id), (to_id, from_id)):
            if friend in my_connection_ids:
                mutual_counts[candidate] = mutual_counts.get(candidate, 0) + 1
                
    my_majors = set(majors_of(me))
    my_interests = {name.lower() for name in interests_of(me)}
    candidates = (completed_students()
        .exclude(id=me.id).exclude(id__in=linked_ids).exclude(id__in=dismissed_ids)
        .select_related("profile").prefetch_related("profile__majors", "profile__interests")
        )
    
    suggestions = []
    for person in candidates:
        mutual = mutual_counts.get(person.id, 0)
        shared_majors = sorted(my_majors.intersection(majors_of(person)))
        shared_interests = sorted(tag for tag in interests_of(person) if tag.lower() in my_interests)
        
        score = (mutual, len(shared_majors), len(shared_interests))
        if mutual:
            reason = f"{mutual} mutual connection{'s' if mutual != 1 else ''}"
        elif shared_majors:
            reason= f"Also studies {shared_majors[0]}"
        elif shared_interests:
            reason = f"Also into {shared_interests[0]}"
        else:
            reason = ""
        suggestions.append({"person": person, "name": display_name(person),
                            "year": class_year_of(person), "photo_url": photo_url_of(person), 
                            "reason": reason, "score": score})
        
        # sort by score first, then alphabetically
        
    suggestions.sort(key=lambda s: (tuple(-n for n in s["score"]), s["name"].lower()))
    return suggestions[:SUGGESTION_LIMIT]
    
@require_GET
def connections_page(request):
    me = request.user
    tab = request.GET.get("tab", "connections")
    if tab not in TABS:
        tab = "connections"
        
    query = request.GET.get("q", "").strip()
    sort = "recent" if request.GET.get("sort") == "recent" else "az"
    
    rows = filter_and_sort(build_rows(me, tab), query, sort)
    return _page(
        request, "connections/index.html", "Connections", "connections",
        tab = tab, query = query, sort = sort, rows = rows,
        received_count = Connection.objects.filter(to_user= me, status = Connection.Pending).count(),
        sent_count = Connection.objects.filter(from_user=me, status=Connection.Pending).count(),
        suggestions = build_suggestions(me),
    )


def back_to_page(request, default_tab="connections"):
    # return to page the buttton was clicked on
    
    next_url = request.POST.get("next", "")
    if url_has_allowed_host_and_scheme(next_url, allowed_hosts = {request.get_host()}):
        return redirect(next_url)
    return redirect(f"/connections/?tab={default_tab}")

@require_POST
def send_request(request, user_id):
    me = request.user
    other = get_object_or_404(completed_students(), id=user_id)
    
    if other == me:
        messages.error(request, "You can't send a connection request to yourself.")
        return back_to_page(request)
    
    existing = Connection.objects.filter(
        Q(from_user=me, to_user=other) | Q(from_user=other, to_user=me)).first()
    if existing is None:
        try:
            with transaction.atomic():
                Connection.objects.create(from_user=me, to_user=other)
                
        except IntegrityError:
            pass
        messages.success(request, f"Request sent to {display_name(other)}.")
    elif existing.status == Connection.Accepted:
        messages.info(request, f"You're already connected with {display_name(other)}.")
    elif existing.from_user_id == me.id:
        messages.info(request, f"You already sent {display_name(other)} a request.")
    else:
        messages.info(request, f"{display_name(other)} already sent you a request. "
                               "Accept it in the Received tab.")
    return back_to_page(request, "sent")


@require_POST
def accept_request(request, pk):
    # Only the person who RECEIVED the request can accept it.
    connection = get_object_or_404(Connection, pk=pk, to_user=request.user,
                                   status=Connection.Pending)
    connection.status = Connection.Accepted
    connection.time_accepted = timezone.now()
    connection.save(update_fields=["status", "time_accepted"])
    messages.success(request, f"You're now connected with {display_name(connection.from_user)}.")
    return back_to_page(request, "received")


@require_POST
def decline_request(request, pk):
    # Deleting the row means the sender just sees it disappear; nobody is notified.
    connection = get_object_or_404(Connection, pk=pk, to_user=request.user,
                                   status=Connection.Pending)
    connection.delete()
    return back_to_page(request, "received")


@require_POST
def cancel_request(request, pk):
    # Only the person who SENT the request can cancel it.
    connection = get_object_or_404(Connection, pk=pk, from_user=request.user,
                                   status=Connection.Pending)
    connection.delete()
    return back_to_page(request, "sent")


@require_POST
def remove_connection(request, pk):
    # Either person can remove it. One row is shared, so deleting it removes it for both.
    connection = get_object_or_404(
        Connection, Q(from_user=request.user) | Q(to_user=request.user),
        pk=pk, status=Connection.Accepted)
    connection.delete()
    return back_to_page(request)


@require_POST
def dismiss_suggestion(request, user_id):
    other = get_object_or_404(User, id=user_id)
    DismissedSuggestion.objects.get_or_create(user=request.user, dismissed_user=other)
    return back_to_page(request)

