from django.shortcuts import render
from .storage import MediaStorageLimit

class MediaLimitMiddleware:
    def __init__(self,get_response):self.get_response=get_response
    def __call__(self,request):return self.get_response(request)
    def process_exception(self,request,exception):
        if isinstance(exception,MediaStorageLimit):
            return render(request,"mediafiles/limit.html",{"title":"Upload limit","message":exception.messages[0]},status=413)
