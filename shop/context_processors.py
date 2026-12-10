from django.conf import settings
from urllib.parse import urlencode

def store(request):
    return {'store_whatsapp': f'https://wa.me/{settings.WHATSAPP_NUMBER}?{urlencode({"text": "Hi Flower Hunt! I’d love some help choosing flowers."})}'}
