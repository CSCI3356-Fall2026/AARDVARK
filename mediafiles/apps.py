from django.apps import AppConfig

class MediaFilesConfig(AppConfig):
    default_auto_field="django.db.models.BigAutoField"
    name="mediafiles"

    def ready(self):
        from .lifecycle import connect_image_cleanup
        connect_image_cleanup()
