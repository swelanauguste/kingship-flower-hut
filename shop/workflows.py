from functools import wraps

from django.http import HttpResponseForbidden
from django.shortcuts import redirect

from .models import StoreSettings


def workflows_enabled(request):
    if not hasattr(request, '_workflows_enabled'):
        request._workflows_enabled = StoreSettings.objects.filter(pk=1, workflows_enabled=True).exists()
    return request._workflows_enabled


def staff_workflow_required(view):
    @wraps(view)
    def wrapped(request, *args, **kwargs):
        if not workflows_enabled(request):
            return HttpResponseForbidden('In-app workflows are disabled.')
        return view(request, *args, **kwargs)

    return wrapped


def website_enquiry_required(view):
    @wraps(view)
    def wrapped(request, *args, **kwargs):
        if workflows_enabled(request):
            return view(request, *args, **kwargs)
        if request.method in ('GET', 'HEAD'):
            code = kwargs.get('code')
            if code:
                return redirect('shop:whatsapp-product', code=code)
            return redirect('shop:whatsapp-general')
        return HttpResponseForbidden('Website enquiries are closed. Please enquire on WhatsApp or call Flower Hut.')

    return wrapped
