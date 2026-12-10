from django.urls import path
from . import views

app_name = "clubs"

urlpatterns = [
    path("", views.index, name="index"),
    path("browse/", views.browse, name="browse"),
    path("apply/", views.apply, name="apply"),
    path("review/", views.review, name="review"),
    path("applications/", views.applications, name="applications"),
    path("<slug:slug>/", views.detail, name="detail"),
    path("<slug:slug>/leave/", views.leave, name="leave"),
    path("<slug:slug>/join/", views.request_join, name="request_join"),
    path("<slug:slug>/join/cancel/", views.cancel_join, name="cancel_join"),
    path("<slug:slug>/manage/requests/<int:request_id>/", views.review_join, name="review_join"),
    path("<slug:slug>/manage/", views.manage, name="manage"),
    path("<slug:slug>/manage/add/", views.add_member, name="add_member"),
    path("<slug:slug>/manage/members/<int:membership_id>/role/", views.set_role, name="set_role"),
    path("<slug:slug>/manage/members/<int:membership_id>/remove/", views.remove_member, name="remove_member"),
    path("<slug:slug>/manage/roles/add/", views.add_role, name="add_role"),
    path("<slug:slug>/manage/roles/<int:role_id>/delete/", views.delete_role, name="delete_role"),
    path("<slug:slug>/edit/", views.edit, name="edit"),
    path("<slug:slug>/manage/transfer/", views.transfer, name="transfer"),
    path("<slug:slug>/chat/", views.group_chat, name="chat"),
    path("<slug:slug>/reapply/", views.reapply, name="reapply"),
    path("<slug:slug>/withdraw/", views.withdraw, name="withdraw"),
    path("<slug:slug>/approve/", views.approve, name="approve"),
    path("<slug:slug>/reject/", views.reject, name="reject"),
    path("<slug:slug>/confirm-officer/", views.confirm_officer, name="confirm_officer"),
]
from clubs import team
urlpatterns += [path("<slug:slug>/team/", team.members, {"kind": "club"}, name="team")]
urlpatterns += [path("invitations/<int:pk>/", team.invitation, name="invitation")]
