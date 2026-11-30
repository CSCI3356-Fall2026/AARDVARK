from django import forms

from .models import Community

MAX_LOGO_BYTES = 5 * 1024 * 1024


class CommunityForm(forms.ModelForm):
    class Meta:
        model = Community
        fields = ["name", "description", "logo"]
        widgets = {
            "name": forms.TextInput(attrs={"class": "form-control", "maxlength": 100,
                                           "placeholder": "e.g. Pickup Soccer"}),
            "description": forms.Textarea(attrs={"class": "form-control", "rows": 5, "maxlength": 1000,
                                                 "placeholder": "What is this community about? Who should join?"}),
            "logo": forms.FileInput(attrs={"class": "form-control",
                                                    "accept": "image/jpeg,image/png"}),
        }

    def clean_name(self):
        name = " ".join(self.cleaned_data["name"].split())
        taken = Community.objects.filter(name__iexact=name).exclude(pk=self.instance.pk)
        if taken.exists():
            raise forms.ValidationError("A community with that name already exists.")
        return name

    def clean_logo(self):
        logo = self.cleaned_data.get("logo")
        if logo and hasattr(logo, "content_type"):
            if logo.content_type not in ("image/jpeg", "image/png"):
                raise forms.ValidationError("Upload a JPG or PNG image.")
            if logo.size > MAX_LOGO_BYTES:
                raise forms.ValidationError("The logo must be 5 MB or smaller.")
        return logo

class CommunityEditForm(CommunityForm):
    remove_logo = forms.BooleanField(required=False, label="Remove current logo",
                                     widget=forms.CheckboxInput(attrs={"class": "form-check-input"}))

    def save(self, commit=True):
        community = super().save(commit=False)
        if self.cleaned_data.get("remove_logo") and "logo" not in self.files:
            community.logo.delete(save=False)
        if commit:
            community.save()
        return community
    