from django.contrib.auth.decorators import login_required
from django.views.decorators.http import require_GET,require_POST
from django.views.decorators.cache import never_cache
from django.http import JsonResponse
from django.shortcuts import render,get_object_or_404,redirect
from .models import Notification
from .services import inbox,payload

@login_required
@never_cache
@require_GET
def index(request):
    return render(request,'notifications/inbox.html',{'title':'Notifications','section':'notifications'})

@login_required
@never_cache
@require_GET
def updates(request):
    items=inbox(request.user)
    return JsonResponse({'items':items,'unread':sum(not n['read'] for n in items)})

@login_required
@require_POST
def read(request,pk):
    notice=get_object_or_404(Notification,recipient=request.user,pk=pk)
    item=payload(notice,request.user)
    Notification.objects.filter(pk=notice.pk,recipient=request.user).update(read=True)
    if request.POST.get('open') and item:return redirect(item['url'])
    return JsonResponse({'ok':True})

@login_required
@require_POST
def read_all(request):
    Notification.objects.filter(recipient=request.user,read=False).update(read=True)
    return JsonResponse({'ok':True})
