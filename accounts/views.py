from django.shortcuts import render, redirect
from django.contrib.auth.decorators import login_required

from frontend import sample_data
from frontend.views import _page
from .constants import MAJORS
from .models import Major, Profile

def template_profile(majors):
    profile = dict(sample_data.PROFILE)
    profile["majors"] = majors
    return profile

@login_required
def profile_view(request):
    profile, _ = Profile.objects.get_or_create(user=request.user)
    majors = [major.name for major in profile.majors.all()]
    return _page(request, "accounts/profile.html", "Profile", "profile", profile=template_profile(majors))
    
@login_required
def profile_edit(request):
    profile, _ = Profile.objects.get_or_create(user=request.user)
    errors = []

    if request.method == "POST":
        submitted = list(dict.fromkeys(request.POST.getlist("majors")))
        if any(major not in MAJORS for major in submitted):
            errors.append("Only official BC majors are allowed.")
        elif not submitted:
            errors.append("At least one major must be selected.")
        else:
            profile.majors.set([Major.objects.get_or_create(name=major)[0] for major in submitted])
            return redirect("accounts:profile")
        majors = [major.name for major in submitted if major in MAJORS]
    else:
        majors = [major.name for major in profile.majors.all()]

    return _page(request, "accounts/profile_edit.html", "Edit Profile", "profile", profile=template_profile(majors), all_majors=MAJORS, errors=errors)