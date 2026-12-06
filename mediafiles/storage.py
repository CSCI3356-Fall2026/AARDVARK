"""Small-demo persistent media. Production uses PostgreSQL bytea, never local disk."""
from io import BytesIO
from PIL import Image
from django.conf import settings
from django.core import signing
from django.core.exceptions import ValidationError
from django.core.files.base import ContentFile
from django.core.files.storage import Storage
from django.db import connection,transaction
from django.db.models import Sum
from django.urls import reverse
from django.utils.deconstruct import deconstructible
from .models import StoredFile

class MediaStorageLimit(ValidationError):
    pass


@deconstructible
class DatabaseMediaStorage(Storage):
    def _open(self,name,mode="rb"):
        if mode not in ("rb","r"):raise ValueError("Media files are read-only after saving.")
        try:stored=StoredFile.objects.get(name=name)
        except StoredFile.DoesNotExist as exc:raise FileNotFoundError(name) from exc
        return ContentFile(bytes(stored.data),name=name)

    @transaction.atomic
    def _save(self,name,content):
        maximum=getattr(settings,"DATABASE_MEDIA_MAX_FILE_BYTES",10*1024*1024)
        content.seek(0);data=content.read(maximum+1)
        if len(data)>maximum:raise MediaStorageLimit("The uploaded image exceeds the storage file limit.")
        if connection.vendor=="postgresql":
            with connection.cursor() as cursor:cursor.execute("SELECT pg_advisory_xact_lock(%s)",[739502184])
        used=StoredFile.objects.aggregate(total=Sum("size"))["total"] or 0
        if used+len(data)>getattr(settings,"DATABASE_MEDIA_MAX_TOTAL_BYTES",200*1024*1024):
            raise MediaStorageLimit("The demo's photo storage is full. Remove unused photos before uploading more.")
        content_type="application/octet-stream"
        try:
            with Image.open(BytesIO(data)) as image:
                content_type={"JPEG":"image/jpeg","PNG":"image/png","WEBP":"image/webp","GIF":"image/gif"}.get(image.format,content_type)
        except (OSError,ValueError):pass
        # Re-check name while holding the allocation lock; never overwrite another image.
        name=self.get_available_name(name)
        StoredFile.objects.create(name=name,data=data,size=len(data),content_type=content_type)
        return name

    def exists(self,name):return StoredFile.objects.filter(name=name).exists()
    def size(self,name):return StoredFile.objects.only("size").get(name=name).size
    def delete(self,name):StoredFile.objects.filter(name=name).delete()
    def url(self,name):
        token=signing.dumps(name,salt="database-media",compress=True)
        return reverse("database_media",args=[token])
    def get_created_time(self,name):return StoredFile.objects.only("created_at").get(name=name).created_at
    get_modified_time=get_created_time
