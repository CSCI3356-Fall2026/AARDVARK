from django.urls import path
from django.views.generic import RedirectView
from marketplace import views as market_views
from frontend import views as frontend_views
from . import views

app_name = "messaging"
urlpatterns = [
    path("", views.inbox, name="inbox"),
    path("individual/", RedirectView.as_view(pattern_name="messaging:inbox"), name="individual"),
    path("club/", views.club_inbox, name="club"),
    path("marketplace/", views.market_inbox, name="marketplace"),
    path("unread/", views.unread, name="unread"),
    path("groups/new/", views.group_create, name="group_create"),
    path("<int:pk>/manage/", views.manage, name="manage"),
    path("<int:pk>/members/", views.members, name="members"),
    path("<int:pk>/leave/", views.leave_group, name="leave"),
    path("<int:pk>/messages/<int:message_id>/action/", views.action, name="action"),
    path("updates/", views.updates, name="updates"),
    path("start/<int:user_id>/", views.start, name="start"),
    path("<int:pk>/", views.inbox, name="conversation"),
    path("<int:pk>/history/", views.history, name="history"),
    path("<int:pk>/send/", views.send, name="send"),
    path("<int:pk>/read/", views.read, name="read"),
]
