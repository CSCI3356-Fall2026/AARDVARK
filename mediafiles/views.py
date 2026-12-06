from django.contrib.auth.decorators import login_not_required
from django.core import signing
from django.http import Http404,HttpResponse
from django.views.decorators.http import require_safe
from .models import StoredFile

@login_not_required
@require_safe
def image(request,token):
    try:name=signing.loads(token,salt="database-media",max_age=3600)
    except signing.BadSignature:raise Http404
    try:stored=StoredFile.objects.get(name=name)
    except StoredFile.DoesNotExist:raise Http404
    response=HttpResponse(bytes(stored.data) if request.method!="HEAD" else b"",content_type=stored.content_type)
    response['Content-Length']=str(stored.size)
    response['Cache-Control']='private, no-store'
    response['X-Content-Type-Options']='nosniff'
    response['Content-Disposition']='inline' if stored.content_type.startswith('image/') else 'attachment'
    return response
