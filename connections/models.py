from django.conf import settings
from django.db import models

class Connection(models.Model):
    
    # This is for the requests
    Pending = "pending"
    Accepted =  "accepted"
    
    StatChoice = [(Pending, "Pending"), (Accepted, "Accepted")]


    from_user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name= "connections_sent" )
    to_user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name= "connections_received" )
    status = models.CharField(max_length=10, choices= StatChoice, default= Pending  )
    
    # for date and time of requests
    
    time_sent = models.DateTimeField(auto_now_add = True)
    time_accepted = models.DateTimeField(null = True, blank = True)
    
    

    class Meta:
        constraints = [
            # 2nd req
            models.UniqueConstraint(fields=["from_user", "to_user"], name="unique_connection_pair"),
            # req to self
            models.CheckConstraint(condition=~models.Q(from_user=models.F("to_user")),
                                name="no_self_connection"),
        ]
    
    def __str__(self):
        return f"{self.from_user} -> {self.to_user} ({self.status})"
    
    def other_user(self,me):
        #The other side of the connection
        return self.to_user if self.from_user_id == me.id else self.from_user

class DismissedSuggestion(models.Model):
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete = models.CASCADE, 
                             related_name="dismissed_suggestions")
    dismissed_user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="+")
    
    created_at = models.DateTimeField(auto_now_add=True)
    
    
    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["user", "dismissed_user"], name="unique_dismissal"),
        ]
    