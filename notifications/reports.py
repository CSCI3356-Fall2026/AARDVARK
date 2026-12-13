from django import forms
from django.contrib.auth import get_user_model
from django.contrib.auth.decorators import login_required
from django.db import transaction
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_http_methods

from events.models import Event
from lostfound.models import FoundItem
from marketplace.models import Listing
from .models import ContentReport, Notification


class ReportForm(forms.ModelForm):
    class Meta:
        model = ContentReport
        fields = ["reason", "details"]
        labels = {"reason": "What’s the concern?", "details": "Details (optional)"}
        widgets = {
            "reason": forms.Select(attrs={"class": "form-select"}),
            "details": forms.Textarea(attrs={"class": "form-control", "rows": 3}),
        }


@login_required
@require_http_methods(["GET", "POST"])
def submit(request, kind, pk):
    targets = {
        "listing": Listing.objects.exclude(seller=request.user),
        "event": Event.objects.visible_to(request.user).exclude(organizer=request.user),
        "found": FoundItem.objects.exclude(finder=request.user),
    }
    if kind not in targets:
        raise Http404
    post = get_object_or_404(targets[kind], pk=pk)
    lookup = {"reporter": request.user, "kind": kind, "post_id": post.pk}
    submitted = ContentReport.objects.filter(**lookup).exists()
    form = ReportForm(request.POST if request.method == "POST" else None)
    if request.method == "POST" and not submitted and form.is_valid():
        with transaction.atomic():
            report, created = ContentReport.objects.get_or_create(
                **lookup, defaults={"title": post.title, **form.cleaned_data}
            )
            if created:
                admins = get_user_model().objects.with_perm(
                    "notifications.view_contentreport", backend="django.contrib.auth.backends.ModelBackend"
                ).filter(is_staff=True, is_active=True)
                Notification.objects.bulk_create([
                    Notification(recipient=admin, actor=request.user, kind="report",
                                 key=f"report:{report.pk}", report=report)
                    for admin in admins
                ])
        return redirect("notifications:report", kind=kind, pk=pk)
    return render(request, "notifications/report.html", {
        "title": "Report a post", "post": post, "form": form, "submitted": submitted,
    })
