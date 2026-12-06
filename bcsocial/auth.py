"""Production sessions belong only to BC-verified Google users."""
from django.contrib.auth.backends import ModelBackend
from django.contrib.auth import get_user_model
from frontend.adapters import is_allowed_google_account

class GoogleSessionBackend(ModelBackend):
    # Password authentication is deliberately unavailable, including admin login.
    def authenticate(self, request, **credentials):
        return None

    def get_user(self, user_id):
        user = get_user_model().objects.filter(pk=user_id, is_active=True).first()
        if user and any(is_allowed_google_account(account.extra_data)
                        for account in user.socialaccount_set.filter(provider="google")):
            return user
        return None
