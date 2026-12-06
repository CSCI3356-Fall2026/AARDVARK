from io import BytesIO

from PIL import Image, ImageOps
from django import forms
from django.core.files.base import ContentFile
from django.core.files.uploadedfile import UploadedFile

from .models import Listing

MAX_PHOTO_BYTES = 5 * 1024 * 1024
MAX_PHOTO_PIXELS = 20_000_000


class ListingForm(forms.ModelForm):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["category"].choices = [("", "Select"), *Listing.Category.choices]

    class Meta:
        model = Listing
        fields = ["title", "price", "category", "description", "photo"]
        widgets = {
            "title": forms.TextInput(attrs={"class": "form-control", "placeholder": "Listing title"}),
            "price": forms.NumberInput(attrs={"class": "form-control", "min": "0", "step": "0.01", "placeholder": "$"}),
            "category": forms.Select(attrs={"class": "form-select"}),
            "description": forms.Textarea(attrs={"class": "form-control", "rows": 3, "placeholder": "Condition, pickup details…"}),
            "photo": forms.ClearableFileInput(attrs={"class": "form-control", "accept": "image/jpeg,image/png,image/webp"}),
        }
        help_texts = {"photo": "Optional. JPG, PNG, or WebP; up to 5 MB and 20 megapixels."}

    def clean_photo(self):
        photo = self.cleaned_data.get("photo")
        if not isinstance(photo, UploadedFile):
            return photo  # Existing photo, no photo, or the clear checkbox.
        if photo.size > MAX_PHOTO_BYTES:
            raise forms.ValidationError("Please choose an image smaller than 5 MB.")
        image_format = photo.image.format
        if image_format not in {"JPEG", "PNG", "WEBP"}:
            raise forms.ValidationError("Please upload a JPG, PNG, or WebP image.")
        if photo.image.width * photo.image.height > MAX_PHOTO_PIXELS:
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
        if output.tell() > MAX_PHOTO_BYTES:
            raise forms.ValidationError("The processed image exceeds 5 MB. Please use a smaller image.")
        extension = {"JPEG": "jpg", "PNG": "png", "WEBP": "webp"}[image_format]
        return ContentFile(output.getvalue(), name=f"photo.{extension}")


class BrowseForm(forms.Form):
    q = forms.CharField(required=False, max_length=200, label="Search listings", widget=forms.SearchInput(attrs={"class": "form-control", "placeholder": "Search listings — “mini fridge”, “desk”…"}))
    category = forms.ChoiceField(required=False, choices=[("", "All categories"), *Listing.Category.choices], widget=forms.Select(attrs={"class": "form-select"}))
    min_price = forms.DecimalField(required=False, min_value=0, max_digits=10, decimal_places=2, label="Minimum price", widget=forms.NumberInput(attrs={"class": "form-control", "min": "0", "step": "0.01"}))
    max_price = forms.DecimalField(required=False, min_value=0, max_digits=10, decimal_places=2, label="Maximum price", widget=forms.NumberInput(attrs={"class": "form-control", "min": "0", "step": "0.01"}))
    sort = forms.ChoiceField(required=False, choices=[("newest", "Newest"), ("oldest", "Oldest"), ("price_asc", "Price: low to high"), ("price_desc", "Price: high to low")], widget=forms.Select(attrs={"class": "form-select"}))

    def clean(self):
        data = super().clean()
        low, high = data.get("min_price"), data.get("max_price")
        if low is not None and high is not None and low > high:
            self.add_error("max_price", "Maximum price must be at least the minimum price.")
        return data


class MessageForm(forms.Form):
    body = forms.CharField(max_length=5000, strip=True, label="Message", widget=forms.Textarea(attrs={"class": "form-control", "rows": 1, "placeholder": "Write a message…", "aria-label": "Message"}))
