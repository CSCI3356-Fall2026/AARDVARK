"""Member management shared by clubs and communities."""
from django.contrib import messages
from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.db.models import Q
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views.decorators.http import require_http_methods

from accounts.discovery import completed_students
from connections.permissions import connected_ids
from notifications.models import Notification
from .models import Club, ClubMembership, MemberInvitation


def configuration(kind):
    from communities.models import Community, CommunityMembership
    if kind == "club":
        return Club, ClubMembership, "club", "clubs"
    return Community, CommunityMembership, "community", "communities"


@require_http_methods(["GET", "POST"])
def members(request, slug, kind="club"):
    model, membership_model, field, namespace = configuration(kind)
    group = get_object_or_404(model, slug=slug)
    if kind == "club" and not group.is_published:
        raise PermissionDenied
    owner = group.manager_id == request.user.pk
    admin = group.memberships.filter(user=request.user, is_admin=True).exists()
    if not (owner or admin):
        raise PermissionDenied
    url = reverse(namespace + ":team", args=[slug])
    if request.method == "POST":
        with transaction.atomic():
            group = model.objects.select_for_update().get(pk=group.pk)
            owner = group.manager_id == request.user.pk
            if not owner and not group.memberships.filter(user=request.user, is_admin=True).exists():
                raise PermissionDenied
            action = request.POST.get("action")
            if action == "invite":
                student = get_object_or_404(completed_students().filter(pk__in=connected_ids(request.user)), pk=request.POST.get("user_id") if request.POST.get("user_id", "").isdigit() else 0)
                if not group.memberships.filter(user=student).exists():
                    invite, _ = MemberInvitation.objects.get_or_create(**{field: group}, recipient=student, defaults={"sender": request.user})
                    if invite.status != "accepted":
                        invite.status = "pending"
                        invite.sender = request.user
                        invite.save(update_fields=["status", "sender"])
                        Notification.objects.update_or_create(recipient=student, key=f"member-invite:{invite.pk}", defaults={"actor": request.user, "kind": "invitation", "invitation": invite, "read": False})
                        messages.success(request, "Invitation sent.")
            elif action == "cancel":
                invite = get_object_or_404(MemberInvitation, **{field: group}, pk=request.POST.get("invitation_id") if request.POST.get("invitation_id", "").isdigit() else 0, status="pending")
                invite.status = "canceled"
                invite.save(update_fields=["status"])
            else:
                member = get_object_or_404(group.memberships.select_related("user"), pk=request.POST.get("membership_id") if request.POST.get("membership_id", "").isdigit() else 0)
                if member.user_id == group.manager_id:
                    raise PermissionDenied("Transfer ownership before changing the owner’s membership.")
                if action in {"promote", "demote", "transfer"} and not owner:
                    raise PermissionDenied
                if action == "remove":
                    if member.is_admin and not owner:
                        raise PermissionDenied
                    member.delete()
                elif action in {"promote", "demote"}:
                    member.is_admin = action == "promote"
                    member.save(update_fields=["is_admin"])
                elif action == "transfer":
                    if request.POST.get("confirm") != "yes" or not completed_students().filter(pk=member.user_id).exists():
                        messages.error(request, "Confirm the transfer and choose a member with a completed profile.")
                    else:
                        membership_model.objects.get_or_create(**{field: group}, user=request.user)
                        group.manager = member.user
                        group.save(update_fields=["manager"])
                        messages.success(request, f"{member.user.get_full_name()} is now the owner.")
                        return redirect(namespace + ":detail", slug=slug)
                else:
                    raise PermissionDenied
        return redirect(url)
    members = group.memberships.select_related("user__profile").order_by("user__first_name", "user__last_name")
    invitations = MemberInvitation.objects.filter(**{field: group}, status="pending").select_related("recipient__profile")
    friends = completed_students().filter(pk__in=connected_ids(request.user)).exclude(pk__in=members.values("user_id")).exclude(pk__in=invitations.values("recipient_id"))
    return render(request, "clubs/team.html", {"title": "Manage members", "group": group, "memberships": members, "owner": owner, "friends": friends, "invitations": invitations, "back_url": reverse(namespace + ":detail", args=[slug]), "advanced_url": reverse("clubs:manage", args=[slug]) if kind == "club" and owner else None})


@require_http_methods(["GET", "POST"])
def invitation(request, pk):
    invite = get_object_or_404(MemberInvitation.objects.select_related("club", "community"), pk=pk, recipient=request.user)
    group = invite.club or invite.community
    kind = "club" if invite.club_id else "community"
    model, membership_model, field, namespace = configuration(kind)
    if request.method == "POST":
        with transaction.atomic():
            group = model.objects.select_for_update().get(pk=group.pk)
            invite = MemberInvitation.objects.select_for_update().get(pk=invite.pk)
            if invite.status == "pending":
                # An inviter who has since lost management rights cannot admit students.
                authorized = group.manager_id == invite.sender_id or group.memberships.filter(user_id=invite.sender_id, is_admin=True).exists()
                if not authorized or (kind == "club" and not group.is_published):
                    invite.status = "canceled"
                elif request.POST.get("decision") == "accept":
                    membership_model.objects.get_or_create(**{field: group}, user=request.user)
                    invite.status = "accepted"
                elif request.POST.get("decision") == "decline":
                    invite.status = "declined"
                else:
                    raise PermissionDenied
                invite.save(update_fields=["status"])
        if invite.status == "accepted":
            return redirect(namespace + ":detail", slug=group.slug)
        return redirect("clubs:invitation", pk=pk)
    return render(request, "clubs/invitation.html", {"title": "Membership invitation", "invitation": invite, "group": group})
