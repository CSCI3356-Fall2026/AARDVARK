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
        path("<int:user_id>/", accounts_views.student_profile, name="student"),
    ], "accounts"))),
    path("clubs/", include("clubs.urls")),
    path("community/", include("communities.urls")),
    path("messages/", include("messaging.urls")),
    path("events/", include("events.urls")),
    path("news/", include("news.urls")),
    path("lost-and-found/", include("lostfound.urls")),
]
