from django.shortcuts import render, redirect
from django.contrib.auth.decorators import login_required
from django.db import transaction
from .discovery import completed_students
from .templatetags.profile_tags import initials

from frontend import sample_data
from frontend.views import _page
from .constants import MAJORS
from .forms import ProfileForm
from .models import Major, Profile, InterestTag
from clubs.models import ClubMembership
from communities.models import CommunityMembership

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
        ClubMembership.objects.filter(user=user, club__status="published")
        .select_related("club", "role")
        .order_by("club__name")
    )
    return [(m.club.name, m.title) for m in memberships]

def user_communities(user):
    """Names of every community this user belongs to."""
    return [m.community.name + (" — Owner" if m.community.manager_id == user.pk else "")
            for m in CommunityMembership.objects.filter(user=user).select_related("community").order_by("community__name")]

def template_profile(profile, values):
    data = dict(sample_data.PROFILE)
    data.update({
        "name": display_name(profile.user),
        "initials": initials(profile.user),
        "email": profile.user.email,
        "clubs": user_clubs(profile.user),
        "communities": user_communities(profile.user),
        "photo_url": photo_url(profile),
        "school_label": dict(Profile.School.choices).get(values["school"], ""),
        **values,
    })
    return data

def saved_values(profile):
    return {
        "year": profile.class_year,
        "first_name": profile.user.first_name, "last_name": profile.user.last_name,
        "primary_major": profile.primary_major.name if profile.primary_major_id else "",
        "majors": [major.name for major in profile.majors.all()],
        "minors": [minor.name for minor in profile.minors.all()],
        "school": profile.school,
        "pronouns": profile.pronouns,
        "bio": profile.bio,
        "interests": [tag.name for tag in profile.interests.all()],
    }

def clean_majors(submitted):
    """Keep official BC programs, in order, without duplicates. Returns (kept, had_invalid)."""
    submitted = list(dict.fromkeys(submitted))
    return [name for name in submitted if name in MAJORS], any(name not in MAJORS for name in submitted)

@login_required
def profile_view(request):
    profile, _ = Profile.objects.get_or_create(user=request.user)
    return _page(request, "accounts/profile.html", "Profile", "profile", profile=template_profile(profile, saved_values(profile))) 
    
@login_required
def profile_edit(request):
    profile, _ = Profile.objects.get_or_create(user=request.user)
    errors = []
    onboarding = not profile.is_complete

    if request.method == "POST":
        form = ProfileForm(request.POST, request.FILES, instance=profile)
        majors, bad_majors = clean_majors(request.POST.getlist("majors"))
        minors, bad_minors = clean_majors(request.POST.getlist("minors"))
        minors = [minor for minor in minors if minor not in majors]
        interests = clean_tags(request.POST.getlist("interests"))
        form_ok = form.is_valid()
        for field, field_errors in form.errors.items():
            label = form.fields[field].label if field in form.fields else ""
            errors.extend([f"{label}: {error}" if label else error for error in field_errors])
        if bad_majors or bad_minors:
            errors.append("Only official BC majors and minors are allowed.")
        primary = form.cleaned_data.get("primary_major", "")
        majors = list(dict.fromkeys(([primary] if primary else []) + majors))
        minors = [minor for minor in minors if minor not in majors]
        if form_ok and not errors:
            with transaction.atomic():
                profile = form.save(commit=False)
                profile.primary_major = Major.objects.get_or_create(name=primary)[0]
                if form.cleaned_data["remove_photo"] and not request.FILES.get("photo"):
                    profile.photo = ""
                profile.save()
                request.user.first_name = form.cleaned_data["first_name"]
                request.user.last_name = form.cleaned_data["last_name"]
                request.user.save(update_fields=["first_name", "last_name"])
                profile.majors.set([Major.objects.get_or_create(name=major)[0] for major in majors])
                profile.minors.set([Major.objects.get_or_create(name=minor)[0] for minor in minors])
                profile.interests.set([get_or_create_tag(name) for name in interests])
            return redirect("home" if onboarding else "accounts:profile")
        profile.refresh_from_db()
        values = {"first_name": request.POST.get("first_name", ""), "last_name": request.POST.get("last_name", ""), "primary_major": request.POST.get("primary_major", ""), "year": to_int(request.POST.get("class_year")), "majors": majors, "minors": minors,
                  "school": request.POST.get("school", ""), "pronouns": request.POST.get("pronouns", ""),
                  "bio": request.POST.get("bio", ""), "interests": interests}
    else:
        values = saved_values(profile)
    return _page(
        request, "accounts/profile_edit.html", "Edit Profile", "profile", 
        profile=template_profile(profile, values),
        all_majors=MAJORS, class_year_choices=profile.CLASS_YEAR_CHOICES, school_choices=Profile.School.choices,
        tag_suggestions=InterestTag.objects.order_by("name").values_list("name", flat=True), 
        errors=errors, onboarding=onboarding)

@login_required
def student_profile(request, user_id):
    from django.contrib.auth import get_user_model
    from django.shortcuts import get_object_or_404
    from messaging.views import person
    student = get_object_or_404(completed_students().select_related("profile"), pk=user_id)
    profile = getattr(student, "profile", None)
    from connections.permissions import connected
    from connections.models import Connection
    from django.db.models import Q
    relation=Connection.objects.filter(Q(from_user=request.user,to_user=student)|Q(from_user=student,to_user=request.user)).first()
    return _page(request, "accounts/student.html", "Student profile", "community",
                 student=student, person=person(student), student_profile=profile, can_message=connected(request.user,student), relation=relation)
