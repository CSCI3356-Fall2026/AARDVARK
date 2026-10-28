"""Move each namespace to its future app without changing template links."""
from django.urls import include, path
from . import views
from accounts import views as accounts_views
from marketplace import views as marketplace_views

urlpatterns = [
    path("", views.landing, name="landing"),
    path("home/", views.home, name="home"),
    path("search/", views.search, name="search"),
    path("profile/", include(([
        path("", accounts_views.profile_view, name="profile"),
        path("edit/", accounts_views.profile_edit, name="edit"),
    ], "accounts"))),
    path("clubs/", include(([path("", views.clubs, name="index")], "clubs"))),
    path("community/", views.community, name="community"),
    path("connections/", include(([path("", views.connections, name="index")], "connections"))),
    path("messages/", include(([
        path("", views.messages, name="inbox"),
        path("individual/", views.message_individual, name="individual"),
        path("club/", views.message_club, name="club"),
        path("marketplace/", marketplace_views.inbox, name="marketplace"),
    ], "messaging"))),
    path("events/", include(([
        path("", views.events, name="index"),
        path("fall-concert/", views.event_detail, name="detail"),
        path("new/", views.event_create, name="create"),
    ], "events"))),
    path("news/", include(([path("", views.news, name="index")], "news"))),
]
