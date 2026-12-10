from io import BytesIO
from PIL import Image, ImageOps
from django.core.files.base import ContentFile
from django.core.files.uploadedfile import UploadedFile
from datetime import datetime
from django import forms
from django.utils import timezone
from .models import Event
from django.db.models import Q
from clubs.models import Club
from communities.models import Community

AUDIENCE_CHOICES = [
    ("all", "Open to all BC students"),
    ("members", "Members of the hosting club or community only"),
]

class EventPhotoInput(forms.ClearableFileInput):
    template_name = "events/widgets/photo_input.html"


class EventForm(forms.ModelForm):
    date = forms.DateField(widget=forms.DateInput(attrs={"type": "date"}))
    time = forms.TimeField(widget=forms.TimeInput(attrs={"type": "time"}))

    crop_x = forms.IntegerField(required=False, min_value=0, max_value=99, widget=forms.HiddenInput)
    crop_y = forms.IntegerField(required=False, min_value=0, max_value=99, widget=forms.HiddenInput)
    crop_width = forms.IntegerField(required=False, min_value=1, max_value=100, widget=forms.HiddenInput)
    crop_height = forms.IntegerField(required=False, min_value=1, max_value=100, widget=forms.HiddenInput)
    host = forms.ChoiceField(required=False, label="Hosted by",
                             help_text="Clubs you manage and communities you belong to.")
    audience = forms.ChoiceField(choices=AUDIENCE_CHOICES, initial="all", required=False, label="Who can see it")

    class Meta:
        model = Event
        fields = ["title", "date", "time", "location", "map_x", "map_y", "description", "category", "host", "audience", "photo"]
        widgets = {"map_x": forms.HiddenInput, "map_y": forms.HiddenInput,
                   "description": forms.Textarea(attrs={"rows": 4}),
                   "photo": EventPhotoInput(attrs={"accept": "image/jpeg,image/png,image/webp"})}
        labels = {"photo": "Cover photo (optional)"}
        help_texts = {"photo": "JPG, PNG, or WebP. Up to 5 MB and 20 megapixels."}

    def __init__(self, *args, user=None, **kwargs):
        super().__init__(*args, **kwargs)
        self._hosts = self._set_host_choices(user)
        if self.instance.pk:
            local = timezone.localtime(self.instance.starts_at)
            self.initial.update(date=local.date(), time=local.time().replace(tzinfo=None))
            if self.instance.club_id:
                self.initial["host"] = f"club:{self.instance.club_id}"
            elif self.instance.community_id:
                self.initial["host"] = f"community:{self.instance.community_id}"
            self.initial["audience"] = "members" if self.instance.members_only else "all"
        for field in self.fields.values():
            field.widget.attrs["class"] = "form-select" if isinstance(field.widget, forms.Select) else "form-control"

    def _set_host_choices(self, user):
        clubs = list(Club.objects.published().filter(Q(manager=user) | Q(memberships__user=user, memberships__is_admin=True)).distinct()) if user else []
        communities = list(Community.objects.filter(memberships__user=user)) if user else []
        # Editing: keep the saved host selectable even if the organizer has since lost access.
        if self.instance.club and self.instance.club not in clubs:
            clubs.append(self.instance.club)
        if self.instance.community and self.instance.community not in communities:
            communities.append(self.instance.community)
        choices = [("", "Just me (no club or community)")]
        if clubs:
            choices.append(("Clubs", [(f"club:{c.pk}", c.name) for c in clubs]))
        if communities:
            choices.append(("Communities", [(f"community:{c.pk}", c.name) for c in communities]))
        self.fields["host"].choices = choices
        hosts = {f"club:{c.pk}": c for c in clubs}
        hosts.update({f"community:{c.pk}": c for c in communities})
        return hosts

    def clean_photo(self):
        photo = self.cleaned_data.get("photo")
        if not isinstance(photo, UploadedFile):
            return photo  # Existing photo, no photo, or the clear checkbox.
        if photo.size > (5 * 1024 * 1024):
            raise forms.ValidationError("Please choose an image smaller than 5 MB.")
        image_format = photo.image.format
        if image_format not in {"JPEG", "PNG", "WEBP"}:
            raise forms.ValidationError("Please upload a JPG, PNG, or WebP image.")
        if photo.image.width * photo.image.height > 20_000_000:
            raise forms.ValidationError("Please choose an image no larger than 20 megapixels.")
        # Decode and re-encode: strip metadata, embedded payloads, and untrusted filenames.
        try:
            photo.seek(0)
            with Image.open(photo) as original:
                image = ImageOps.exif_transpose(original)
                image.load()
                if image_format == "JPEG":
                    image = image.convert("RGB")
                output = BytesIO()
                image.save(output, format=image_format)
        except (OSError, ValueError, Image.DecompressionBombError) as exc:
            raise forms.ValidationError("This image could not be read. Please choose another.") from exc
        if output.tell() > (5 * 1024 * 1024):
            raise forms.ValidationError("The processed image exceeds 5 MB. Please use a smaller image.")
        extension = {"JPEG": "jpg", "PNG": "png", "WEBP": "webp"}[image_format]
        self.original_upload = ContentFile(output.getvalue(), name=f"original.{extension}")
        return ContentFile(output.getvalue(), name=f"photo.{extension}")


    def clean(self):
        data = super().clean()
        host = self._hosts.get(data.get("host") or "")
        self.instance.club = host if isinstance(host, Club) else None
        self.instance.community = host if isinstance(host, Community) else None
        self.instance.members_only = data.get("audience") == "members"
        if self.instance.members_only and host is None:
            self.add_error("audience", "Pick a club or community above to make the event members-only.")
        if data.get("date") and data.get("time"):
            # Django's DateTimeField rejects ambiguous/nonexistent local DST times.
            try:
                starts_at = forms.DateTimeField().clean(datetime.combine(data["date"], data["time"]))
            except forms.ValidationError as error:
                raise forms.ValidationError(error.messages)
            if starts_at <= timezone.now():
                raise forms.ValidationError("Choose a future date and time.")
            self.instance.starts_at = starts_at
        if (data.get("map_x") is None) != (data.get("map_y") is None):
            raise forms.ValidationError("Please place the map pin again.")
        names = ("crop_x", "crop_y", "crop_width", "crop_height")
        values = [data.get(name) for name in names]
        if any(value is not None for value in values):
            if any(value is None for value in values):
                raise forms.ValidationError("Please select a complete crop area.")
            x, y, width, height = values
            if x + width > 100 or y + height > 100:
                raise forms.ValidationError("The crop must stay inside the photo.")
            photo = data.get("photo")
            if photo and not self.files.get("photo") and self.instance.original_photo:
                photo = self.instance.original_photo
            if not photo:
                raise forms.ValidationError("Choose a photo before cropping.")
            try:
                photo.open("rb")
                with Image.open(photo) as original:
                    image = ImageOps.exif_transpose(original)
                    if image.width * image.height > 20_000_000:
                        raise forms.ValidationError("Please choose an image no larger than 20 megapixels.")
                    left, top = int(image.width * x / 100), int(image.height * y / 100)
                    right = min(image.width, max(left + 1, int(image.width * (x + width) / 100)))
                    bottom = min(image.height, max(top + 1, int(image.height * (y + height) / 100)))
                    cropped = image.crop((left, top, right, bottom))
                    output = BytesIO()
                    image_format = original.format if original.format in {"JPEG", "PNG", "WEBP"} else "PNG"
                    if image_format == "JPEG":
                        cropped = cropped.convert("RGB")
                    cropped.save(output, format=image_format)
                if output.tell() > 5 * 1024 * 1024:
                    raise forms.ValidationError("The cropped image exceeds 5 MB.")
                extension = {"JPEG": "jpg", "PNG": "png", "WEBP": "webp"}[image_format]
                data["photo"] = ContentFile(output.getvalue(), name=f"photo.{extension}")
            except (OSError, ValueError, Image.DecompressionBombError) as exc:
                raise forms.ValidationError("Unable to crop this photo. Please choose another.") from exc
            finally:
                photo.close()
        return data


class EventFilterForm(forms.Form):
    community = forms.ModelChoiceField(queryset=Community.objects.all(), required=False, widget=forms.HiddenInput)
    q = forms.CharField(required=False, max_length=160, label="Search events", widget=forms.SearchInput(attrs={"placeholder": "Search events, hosts, or keywords..."}))
    category = forms.ChoiceField(required=False, choices=[("", "All categories"), *Event.Category.choices])
    when = forms.ChoiceField(required=False, label="Date", choices=[("", "Any date"), ("today", "Today"), ("week", "Next 7 days"), ("month", "This month"), ("custom", "Custom dates")])
    date_from = forms.DateField(required=False, widget=forms.DateInput(attrs={"type": "date"}))
    date_to = forms.DateField(required=False, widget=forms.DateInput(attrs={"type": "date"}))
    sort = forms.ChoiceField(required=False, choices=[("soonest", "Soonest first"), ("latest", "Latest first")])

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for field in self.fields.values():
            field.widget.attrs["class"] = "form-select" if isinstance(field.widget, forms.Select) else "form-control"

    def clean(self):
        data = super().clean()
        if data.get("when") == "custom" and not data.get("date_from") and not data.get("date_to"):
            raise forms.ValidationError("Choose at least one date for your custom range.")
        if data.get("date_from") and data.get("date_to") and data["date_from"] > data["date_to"]:
            raise forms.ValidationError("The end date must be on or after the start date.")
        return data
