from django.urls import reverse

def store(request):
    return {'store_whatsapp': reverse('shop:whatsapp-general')}
