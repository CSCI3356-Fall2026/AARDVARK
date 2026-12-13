from django.conf import settings
from django.db import models

class Notification(models.Model):
    recipient=models.ForeignKey(settings.AUTH_USER_MODEL,on_delete=models.CASCADE,related_name="notifications")
    actor=models.ForeignKey(settings.AUTH_USER_MODEL,on_delete=models.CASCADE,related_name="acted_notifications")
    kind=models.CharField(max_length=12,choices=[("connection","Connection request"),("rsvp","Event RSVP"),("message","Message"),("club","Club"),("lostfound","Lost & Found"),("report","Content report"),("invitation","Invitation")])
    key=models.CharField(max_length=100)
    invitation = models.ForeignKey("clubs.MemberInvitation", null=True, blank=True, on_delete=models.CASCADE)
    report = models.ForeignKey("ContentReport", null=True, blank=True, on_delete=models.CASCADE)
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


class ContentReport(models.Model):
    reporter = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL)
    kind = models.CharField(max_length=16, choices=[("listing", "Marketplace listing"), ("event", "Event"), ("found", "Lost & Found post")])
    post_id = models.PositiveBigIntegerField()
    title = models.CharField(max_length=160)
    reason = models.CharField(max_length=24, choices=[("inappropriate", "Inappropriate content"), ("harassment", "Harassment"), ("scam", "Spam or scam"), ("other", "Other concern")])
    details = models.CharField(max_length=1000, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    reviewed = models.BooleanField(default=False)

    class Meta:
        ordering = ["reviewed", "-created_at"]
        constraints = [models.UniqueConstraint(fields=["reporter", "kind", "post_id"], name="one_report_per_student_post")]

    def __str__(self):
        return f"{self.get_kind_display()} · {self.title}"
