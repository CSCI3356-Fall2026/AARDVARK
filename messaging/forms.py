from django import forms

class MessageForm(forms.Form):
    body = forms.CharField(max_length=5000, strip=True, widget=forms.Textarea(attrs={"rows": 2, "placeholder": "Write a message…", "class": "form-control", "aria-label": "Message"}))
    client_id = forms.UUIDField(widget=forms.HiddenInput)
