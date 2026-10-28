from .models import Profile
#allows the profile photo to be used in all templates/pages so it can show up in sidebar
def profile_photo(request):
    if not request.user.is_authenticated:
        return {"nav_photo_url": ""}
    profile = Profile.objects.filter(user=request.user).first()
    url = profile.photo.url if profile and profile.photo else ""
    return {"nav_photo_url": url}