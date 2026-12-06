from django import forms
from django.utils import timezone

from marketplace.forms import ListingForm

from .models import Claim, FoundItem

# Suggestions for the location box; students can still type any place.
CAMPUS_SPOTS = [
    "O'Neill Library", "Bapst Library", "Gasson Hall", "Fulton Hall", "Stokes Hall", "Devlin Hall",
    "Higgins Hall", "Merkert Center", "Carney Hall", "McGuinn Hall", "245 Beacon Street",
    "Corcoran Commons (Lower)", "McElroy Commons", "Stuart Dining Hall", "Eagle's Nest", "Hillside Cafe",
    "Margot Connell Recreation Center", "Conte Forum", "Alumni Stadium", "Robsham Theater", "St. Mary's Hall",
    "The Mods", "Upper Campus", "Lower Campus", "Newton Campus", "Brighton Campus", "Middle Campus Quad",
    "Commonwealth Ave bus stop", "BC shuttle (Comm Ave)", "BC shuttle (Newton)", "Green Line (BC stop)",
]

DATE_INPUT = {"type": "date"}


def _not_in_future(day):
    if day and day > timezone.localdate():
        raise forms.ValidationError("That date is in the future.")
    return day


class FoundItemForm(forms.ModelForm):
    # Same photo checks as Marketplace: JPG/PNG/WebP under 5 MB, re-saved so hidden
    # metadata (like the GPS location in phone photos) is stripped.
    clean_photo = ListingForm.clean_photo

    class Meta:
        model = FoundItem
        fields = ["title", "category", "photo", "location", "found_on", "at_bcpd", "description", "question"]
        labels = {
            "title": "What did you find?",
            "category": "Category",
            "photo": "Photo",
            "location": "Where you found it",
            "found_on": "Date found",
            "at_bcpd": "I turned it in to the BC Police Department",
            "description": "Description",
            "question": "A question only the owner could answer (optional)",
        }
        widgets = {
            "title": forms.TextInput(attrs={"class": "form-control", "placeholder": "e.g. White AirPods Pro case"}),
            "category": forms.Select(attrs={"class": "form-select"}),
            "photo": forms.ClearableFileInput(attrs={"class": "form-control", "accept": "image/jpeg,image/png,image/webp"}),
            "location": forms.TextInput(attrs={"class": "form-control", "list": "campus-spots", "placeholder": "e.g. O'Neill Library, 3rd floor"}),
            "found_on": forms.DateInput(attrs={"class": "form-control", **DATE_INPUT}, format="%Y-%m-%d"),
            "at_bcpd": forms.CheckboxInput(attrs={"class": "form-check-input"}),
            "description": forms.Textarea(attrs={"class": "form-control", "rows": 3, "placeholder": "General description only. Keep identifying details to yourself."}),
            "question": forms.TextInput(attrs={"class": "form-control", "placeholder": "e.g. What's engraved on the case?"}),
        }
        help_texts = {
            "photo": "Show what it is, but hide what proves whose it is: names, ID numbers, serial numbers, engravings, lock screens, what's inside.",
            "question": "Claimants must answer it. Only you see their answers, and you decide if they're right.",
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["category"].choices = [("", "Select"), *FoundItem.Category.choices]
        if not self.instance.pk:
            self.initial.setdefault("found_on", timezone.localdate())

    def clean_found_on(self):
        return _not_in_future(self.cleaned_data.get("found_on"))


class ClaimForm(forms.ModelForm):
    class Meta:
        model = Claim
        fields = ["lost_location", "lost_on", "details", "answer"]
        labels = {
            "lost_location": "Where do you think you lost it?",
            "lost_on": "When did you lose it?",
            "details": "Describe something about it that isn't in the photo",
        }
        widgets = {
            "lost_location": forms.TextInput(attrs={"class": "form-control", "list": "campus-spots", "placeholder": "e.g. O'Neill, studying on the 3rd floor"}),
            "lost_on": forms.DateInput(attrs={"class": "form-control", **DATE_INPUT}, format="%Y-%m-%d"),
            "details": forms.Textarea(attrs={"class": "form-control", "rows": 4, "placeholder": "Scratches, stickers, a name or engraving, the case color, what's inside, the lock screen…"}),
            "answer": forms.TextInput(attrs={"class": "form-control"}),
        }

    def __init__(self, *args, item, **kwargs):
        super().__init__(*args, **kwargs)
        if item.question:
            self.fields["answer"].required = True
            self.fields["answer"].label = f"The finder asks: {item.question}"
        else:
            del self.fields["answer"]
        if item.category == FoundItem.Category.ELECTRONICS:
            self.fields["details"].help_text = (
                "Tip: the serial number (in your phone's Bluetooth or Find My settings) is the strongest proof. "
                "You can also show the finder your Find My app in person.")

    def clean_lost_on(self):
        return _not_in_future(self.cleaned_data.get("lost_on"))


class BrowseForm(forms.Form):
    q = forms.CharField(required=False, max_length=200, widget=forms.SearchInput(attrs={"class": "form-control", "placeholder": "Search found items — “airpods”, “keys”, “O'Neill”…"}))
    category = forms.ChoiceField(required=False, choices=[("", "All categories"), *FoundItem.Category.choices], widget=forms.Select(attrs={"class": "form-select"}))
    where = forms.ChoiceField(required=False, label="Where it is now", choices=[("", "Anywhere"), ("finder", "With the student who found it"), ("bcpd", "At BCPD")], widget=forms.Select(attrs={"class": "form-select"}))


class MessageForm(forms.Form):
    body = forms.CharField(max_length=2000, strip=True, label="Message", widget=forms.Textarea(attrs={"class": "form-control", "rows": 1, "placeholder": "Write a message…", "aria-label": "Message"}))
