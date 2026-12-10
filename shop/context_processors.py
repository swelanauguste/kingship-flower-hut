from django.conf import settings

def store(request):
    return {'store_call': 'tel:+' + settings.STORE_PHONE, 'store_phone_display': '+1 (758) 284-5648'}
