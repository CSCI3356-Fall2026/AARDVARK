from django import forms
from django.utils import timezone

from .models import Club

MAX_LOGO_MB = 5


class ClubForm(forms.ModelForm):
    """The details a club's manager can edit. Name and manager stay admin-only."""

    class Meta:
        model = Club
        fields = ["description", "category", "meeting_schedule", "logo", "banner", "founded_year", "contact_email",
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
            "category": forms.Select(attrs={"class": "form-select"}),
            "meeting_schedule": forms.TextInput(attrs={"class": "form-control"}),
            "description": forms.Textarea(attrs={"class": "form-control", "rows": 4}),
            "logo": forms.ClearableFileInput(attrs={"accept": "image/jpeg,image/png"}),
            "founded_year": forms.NumberInput(attrs={"class": "form-control"}),
            "contact_email": forms.EmailInput(attrs={"class": "form-control"}),
            "contact_link": forms.URLInput(attrs={"class": "form-control"}),
            "join_info": forms.Textarea(attrs={"class": "form-control", "rows": 3}),
            "join_link": forms.URLInput(attrs={"class": "form-control"}),
        }

    def clean_banner(self):
        image = self.cleaned_data.get("banner")
        if image and hasattr(image, "content_type"):
            if image.size > 5 * 1024 * 1024 or image.image.format not in {"JPEG", "PNG", "WEBP"}:
                raise forms.ValidationError("Choose a JPG, PNG or WebP image under 5 MB.")
        return image

    def clean_category(self):
        return self.cleaned_data.get("category") or Club.Category.OTHER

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

class ClubApplicationForm(ClubForm):
    """Everything the club page shows, plus what reviewers need."""

    class Meta(ClubForm.Meta):
        fields = ["name", "description", "category", "meeting_schedule", "logo", "banner", "founded_year", "contact_email", "contact_link",
                  "join_info", "join_link", "applicant_role", "proof_link", "officer_email"]
        labels = {**ClubForm.Meta.labels, "name": "Club name", "applicant_role": "Your role in the club",
                  "proof_link": "Proof the club exists", "officer_email": "Second officer or advisor"}
        help_texts = {"proof_link": "A link to the club's official BC listing, website, or social account.",
                      "officer_email": "Their BC email. They'll be asked to confirm you run this club."}
        widgets = {**ClubForm.Meta.widgets,
                   "name": forms.TextInput(attrs={"class": "form-control", "maxlength": 150}),
                   "applicant_role": forms.TextInput(attrs={"class": "form-control", "placeholder": "e.g. President"}),
                   "proof_link": forms.URLInput(attrs={"class": "form-control"}),
                   "officer_email": forms.EmailInput(attrs={"class": "form-control"})}

    def __init__(self, *args, user, **kwargs):
        super().__init__(*args, **kwargs)
        self.user = user
        self.fields["applicant_role"].required = True
        self.fields["proof_link"].required = True

    def clean_name(self):
        name = " ".join(self.cleaned_data["name"].split())
        if Club.objects.filter(name__iexact=name).exclude(pk=self.instance.pk).exists():
            raise forms.ValidationError("A club with that name already exists or is under review.")
        return name

    def clean_officer_email(self):
        email = (self.cleaned_data.get("officer_email") or "").strip().lower()
        if email and not email.endswith("@bc.edu"):
            raise forms.ValidationError("Use their @bc.edu email.")
        if email and email == (self.user.email or "").lower():
            raise forms.ValidationError("Name someone other than yourself.")
        return email
