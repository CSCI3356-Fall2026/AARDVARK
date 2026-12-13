from django.urls import path

from . import views

app_name = "communities"

urlpatterns = [
    path("", views.index, name="index"),
    path("browse/", views.browse, name="browse"),
    path("create/", views.create, name="create"),
    path("<slug:slug>/", views.detail, name="detail"),
    path("<slug:slug>/join/", views.join, name="join"),
    path("<slug:slug>/leave/", views.leave, name="leave"),
    path("<slug:slug>/edit/", views.edit, name="edit"),
    path("<slug:slug>/members/", views.manage_members, name="members"),
    path("<slug:slug>/transfer/", views.transfer, name="transfer"),
    path("<slug:slug>/delete/", views.delete, name="delete"),
    path("<slug:slug>/chat/", views.group_chat, name="chat"),
]
from clubs import team
urlpatterns += [path("<slug:slug>/team/", team.members, {"kind": "community"}, name="team")]
