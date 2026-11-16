from django import forms
from .models import Profile

MAX_PHOTO_MB = 5

class ProfileForm(forms.ModelForm):
    class Meta:
        model = Profile
        fields = ["photo", "class_year", "school", "pronouns", "bio"]
        labels = {"class_year": "Class Year", "school": "School", "pronouns": "Pronouns"}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["class_year"].required = True

    def clean_pronouns(self):
        return " ".join(self.cleaned_data.get("pronouns", "").split())

    def clean_photo(self):
        photo = self.cleaned_data.get("photo")
        if photo and hasattr(photo, "content_type"):
            if photo.content_type not in ("image/jpeg", "image/png"):
                raise forms.ValidationError("Photo must be a JPEG or PNG image.")
            if photo.size > MAX_PHOTO_MB * 1024 * 1024:
                raise forms.ValidationError(f"Photo size must be under {MAX_PHOTO_MB}MB")
        return photo
      