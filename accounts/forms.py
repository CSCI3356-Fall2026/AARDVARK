from django import forms
from .models import Profile
from .constants import MAJORS

MAX_PHOTO_MB = 5

class ProfileForm(forms.ModelForm):
    remove_photo = forms.BooleanField(required=False, label="Remove profile photo")
    first_name = forms.CharField(max_length=150)
    last_name = forms.CharField(max_length=150)
    primary_major = forms.ChoiceField(choices=[("", "Select primary major"), *[(m, m) for m in MAJORS]])
    class Meta:
        model = Profile
        fields = ["photo", "class_year", "school", "pronouns", "bio"]
        labels = {"class_year": "Class Year", "school": "School", "pronouns": "Pronouns"}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["class_year"].required = True
        if self.instance.user_id:
            self.fields["first_name"].initial = self.instance.user.first_name
            self.fields["last_name"].initial = self.instance.user.last_name
            self.fields["primary_major"].initial = self.instance.primary_major.name if self.instance.primary_major_id else ""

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
