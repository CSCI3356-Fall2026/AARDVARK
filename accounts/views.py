from django.shortcuts import render, redirect
from django.contrib.auth.decorators import login_required

from frontend import sample_data
from frontend.views import _page
from .constants import MAJORS
from .forms import ProfileForm
from .models import Major, Profile, InterestTag
from clubs.models import ClubMembership

MAX_TAGS = 10
MAX_TAG_LENGTH = 100

def clean_tags(initial_tags):
    seen, tags = set(), []
    for tag in initial_tags:
        tag = " ".join(tag.split())[:MAX_TAG_LENGTH]
        if tag and tag.lower() not in seen:
            seen.add(tag.lower())
            tags.append(tag)
    return tags[:MAX_TAGS]

def get_or_create_tag(name):
    existing = InterestTag.objects.filter(name__iexact=name).first()
    return existing or InterestTag.objects.create(name=name)

def to_int(value):
    try:
        return int(value)
    except (TypeError, ValueError):
        return None

def photo_url(profile):
    return profile.photo.url if profile.photo else ""

def display_name(user):
    if user.get_full_name():
        return user.get_full_name()
    if hasattr(user, "socialaccount_set"):
        account = user.socialaccount_set.filter(provider="google").first()
        if account and account.extra_data.get("name"):
            return account.extra_data["name"]
    return user.email or user.username

def user_clubs(user):
    """Lists every club and title within the club this user belongs to."""
    memberships = (
        ClubMembership.objects.filter(user=user)
        .select_related("club", "role")
        .order_by("club__name")
    )
    return [(m.club.name, m.title) for m in memberships]

def template_profile(profile, year, majors, bio, interests):
    data = dict(sample_data.PROFILE)
    data.update({
        "name": display_name(profile.user),
        "email": profile.user.email,
        "clubs": user_clubs(profile.user),
        "photo_url": photo_url(profile),
        "year": year,
        "majors": majors,
        "bio": bio,
        "interests": interests,
    })
    return data

def saved_values(profile):
    return (profile.class_year, [major.name for major in profile.majors.all()], profile.bio, [tag.name for tag in profile.interests.all()])

@login_required
def profile_view(request):
    profile, _ = Profile.objects.get_or_create(user=request.user)
    return _page(request, "accounts/profile.html", "Profile", "profile", profile=template_profile(profile, *saved_values(profile))) 
    
@login_required
def profile_edit(request):
    profile, _ = Profile.objects.get_or_create(user=request.user)
    errors = []

    if request.method == "POST":
        form = ProfileForm(request.POST, request.FILES, instance=profile)
        submitted_majors = list(dict.fromkeys(request.POST.getlist("majors")))
        majors = [major for major in submitted_majors if major in MAJORS]
        interests = clean_tags(request.POST.getlist("interests"))
        form_ok = form.is_valid()
        for field, field_errors in form.errors.items():
            label = form.fields[field].label if field in form.fields else ""
            errors.extend([f"{label}: {error}" if label else error for error in field_errors])
        if any(major not in MAJORS for major in submitted_majors):
            errors.append("Only official BC majors are allowed.")
        if not majors:
            errors.append("At least one major must be selected.")
        if form_ok and not errors:
            profile = form.save()
            profile.majors.set([Major.objects.get_or_create(name=major)[0] for major in majors])
            profile.interests.set([get_or_create_tag(name) for name in interests])
            return redirect("accounts:profile")
        profile.refresh_from_db()
        year = to_int(request.POST.get("class_year"))
        bio = request.POST.get("bio", "")
    else:
        year, majors, bio, interests = saved_values(profile)
    return _page(
        request, "accounts/profile_edit.html", "Edit Profile", "profile", 
        profile=template_profile(profile, year, majors, bio, interests), 
        all_majors=MAJORS, class_year_choices=profile.CLASS_YEAR_CHOICES, 
        tag_suggestions=InterestTag.objects.order_by("name").values_list("name", flat=True), 
        errors=errors)