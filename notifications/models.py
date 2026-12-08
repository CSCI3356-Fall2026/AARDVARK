from django.conf import settings
from django.db import models

class Notification(models.Model):
    recipient=models.ForeignKey(settings.AUTH_USER_MODEL,on_delete=models.CASCADE,related_name="notifications")
    actor=models.ForeignKey(settings.AUTH_USER_MODEL,on_delete=models.CASCADE,related_name="acted_notifications")
    kind=models.CharField(max_length=12,choices=[("connection","Connection request"),("rsvp","Event RSVP"),("message","Message"),("club","Club"),("lostfound","Lost & Found")])
    key=models.CharField(max_length=100)
    connection=models.ForeignKey("connections.Connection",null=True,blank=True,on_delete=models.CASCADE)
    event=models.ForeignKey("events.Event",null=True,blank=True,on_delete=models.CASCADE)
    club=models.ForeignKey("clubs.Club",null=True,blank=True,on_delete=models.CASCADE)    
    club_join_request=models.ForeignKey("clubs.ClubJoinRequest",null=True,blank=True,on_delete=models.CASCADE)
    claim=models.ForeignKey("lostfound.Claim",null=True,blank=True,on_delete=models.CASCADE)
    conversation=models.ForeignKey("messaging.Conversation",null=True,blank=True,on_delete=models.CASCADE)
    marketplace=models.ForeignKey("marketplace.MarketplaceConversation",null=True,blank=True,on_delete=models.CASCADE)
    message_id=models.PositiveBigIntegerField(default=0)
    updated_at=models.DateTimeField(auto_now=True)
    read=models.BooleanField(default=False)
    class Meta:
        ordering=["-updated_at","-pk"]
        constraints=[models.UniqueConstraint(fields=["recipient","key"],name="unique_recipient_notice")]
        indexes=[models.Index(fields=["recipient","read","-updated_at"],name="notice_inbox_idx")]
