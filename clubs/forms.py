from django import forms
from django.utils import timezone

from .models import Club

MAX_LOGO_MB = 5


class ClubForm(forms.ModelForm):
    """The details a club's manager can edit. Name and manager stay admin-only."""

    class Meta:
        model = Club
        fields = ["description", "logo", "founded_year", "contact_email",
                  "contact_link", "join_info", "join_link"]
        labels = {
            "description": "Description",
            "logo": "Logo",
            "founded_year": "Founded year",
            "contact_email": "Contact email",
            "contact_link": "Website or social link",
            "join_info": "How to join",
            "join_link": "Application or interest form link",
        }
        widgets = {
            "description": forms.Textarea(attrs={"class": "form-control", "rows": 4}),
            "logo": forms.ClearableFileInput(attrs={"accept": "image/jpeg,image/png"}),
            "founded_year": forms.NumberInput(attrs={"class": "form-control"}),
            "contact_email": forms.EmailInput(attrs={"class": "form-control"}),
            "contact_link": forms.URLInput(attrs={"class": "form-control"}),
            "join_info": forms.Textarea(attrs={"class": "form-control", "rows": 3}),
            "join_link": forms.URLInput(attrs={"class": "form-control"}),
        }

    def clean_founded_year(self):
        year = self.cleaned_data.get("founded_year")
        this_year = timezone.now().year
        if year is not None and not 1863 <= year <= this_year:
            raise forms.ValidationError(f"Enter a year between 1863 and {this_year}.")
        return year

    def clean_logo(self):
        logo = self.cleaned_data.get("logo")
        # Only check newly uploaded files; an existing logo has no content_type
        if logo and hasattr(logo, "content_type"):
            if logo.content_type not in ("image/jpeg", "image/png"):
                raise forms.ValidationError("Logo must be a JPG or PNG.")
            if logo.size > MAX_LOGO_MB * 1024 * 1024:
                raise forms.ValidationError("Logo must be 5MB or smaller.")
        return logo