from django.shortcuts import redirect
from .models import Profile
from django.http import JsonResponse
from django.urls import reverse

EXEMPT_URL_NAMES = {"accounts:edit", "landing", "health", "database_media",}
EXEMPT_VIEW_MODELS = ("allauth.", "django.contrib.admin", "django.contrib.staticfiles", "django.views.static",)
#sends signed in users to edit profile until required fields (major and class year) are filled in
class ProfileCompletionMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response
    def __call__(self, request):
        return self.get_response(request)
    def process_view(self, request, view_func, view_args, view_kwargs):
        if not request.user.is_authenticated:
            return None
        match = request.resolver_match
        if match and match.view_name in EXEMPT_URL_NAMES:
            return None
        if view_func.__module__.startswith(EXEMPT_VIEW_MODELS):
            return None
        profile = Profile.objects.filter(user=request.user).first()
        if profile and profile.is_complete:
            return None
        if (request.method not in {"GET", "HEAD"} or "application/json" in request.headers.get("Accept", "")
                or request.content_type == "application/json"):
            return JsonResponse({"error": "profile_incomplete", "redirect": reverse("accounts:edit")}, status=403)
        return redirect("accounts:edit")
