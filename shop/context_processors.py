from django.conf import settings
from .workflows import workflows_enabled

def store(request):
    return {
        'store_call': 'tel:+' + settings.STORE_PHONE,
        'store_phone_display': '+1 (758) 284-5648',
        'workflows_enabled': workflows_enabled(request),
    }
