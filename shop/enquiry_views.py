from datetime import timedelta
from urllib.parse import urlencode
from django.conf import settings
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_http_methods, require_POST
from django.views.decorators.vary import vary_on_headers
from .analytics import record_usage
from .forms import EnquiryForm
from .models import Product
from .seo import product_seo


def _context(request, product, form, preview=False):
    seo = product_seo(request, product)
    seo.update(title=f'Enquire about {product.name} | Flower Hunt', robots='noindex, nofollow')
    seo.pop('schema', None)
    return {'product': product, 'form': form, 'preview': preview,
            'message': form.message_for(product) if preview else '',
            'show_examples': settings.DEBUG, 'seo': seo}


def _render(request, product, form, preview=False):
    template = 'shop/partials/enquiry_review.html' if preview else 'shop/partials/enquiry_form.html'
    if request.headers.get('HX-Request') != 'true':
        template = 'shop/enquiry.html'
    response = render(request, template, _context(request, product, form, preview))
    response['X-Robots-Tag'] = 'noindex, nofollow'
    return response


@never_cache
@vary_on_headers('HX-Request')
@require_http_methods(['GET', 'POST'])
def enquiry(request, code):
    product = get_object_or_404(Product, code=code, available=True)
    initial = {}
    if settings.DEBUG and request.method == 'GET' and request.GET.get('demo') in {'collection', 'delivery'}:
        delivery = request.GET['demo'] == 'delivery'
        initial = {'preferred_date': timezone.localdate() + timedelta(days=7),
                   'fulfilment': 'delivery' if delivery else 'collection',
                   'delivery_area': 'Castries' if delivery else '',
                   'card_message': 'Happy birthday! Wishing you a lovely day.' if delivery else 'Thank you for everything. You make every day brighter.'}
    form = EnquiryForm(request.POST if request.method == 'POST' else None, initial=initial)
    return _render(request, product, form, preview=request.method == 'POST' and form.is_valid() and request.POST.get('edit') != '1')


@never_cache
@require_POST
def open_whatsapp(request, code):
    # Recheck current availability and price; neither comes from hidden fields.
    product = get_object_or_404(Product, code=code, available=True)
    form = EnquiryForm(request.POST)
    if not form.is_valid():
        return _render(request, product, form)
    record_usage(request, 'whatsapp_product', product.code)
    response = redirect(f'https://wa.me/{settings.WHATSAPP_NUMBER}?{urlencode({"text": form.message_for(product)})}')
    response['X-Robots-Tag'] = 'noindex, nofollow'
    return response
