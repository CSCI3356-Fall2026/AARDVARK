from django.urls import path
from . import views

app_name = "clubs"

urlpatterns = [
    path("", views.index, name="index"),
    path("browse/", views.browse, name="browse"),
    path("<slug:slug>/", views.detail, name="detail"),
    path("<slug:slug>/leave/", views.leave, name="leave"),
    path("<slug:slug>/manage/", views.manage, name="manage"),
    path("<slug:slug>/manage/add/", views.add_member, name="add_member"),
    path("<slug:slug>/manage/members/<int:membership_id>/role/", views.set_role, name="set_role"),
    path("<slug:slug>/manage/members/<int:membership_id>/remove/", views.remove_member, name="remove_member"),
    path("<slug:slug>/manage/roles/add/", views.add_role, name="add_role"),
    path("<slug:slug>/manage/roles/<int:role_id>/delete/", views.delete_role, name="delete_role"),
    path("<slug:slug>/edit/", views.edit, name="edit"),
    path("<slug:slug>/manage/transfer/", views.transfer, name="transfer"),
    path("<slug:slug>/chat/", views.group_chat, name="chat"),
]