from django.db import models

class StoredFile(models.Model):
    name=models.CharField(max_length=500,unique=True)
    data=models.BinaryField()
    size=models.PositiveIntegerField()
    content_type=models.CharField(max_length=80,default="application/octet-stream")
    created_at=models.DateTimeField(auto_now_add=True)
