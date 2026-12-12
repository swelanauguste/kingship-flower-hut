from datetime import timedelta
import uuid
from django.conf import settings
from django.db import transaction
from django.http import HttpResponseBadRequest
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_http_methods, require_POST, require_safe
from django.views.decorators.vary import vary_on_headers
from .workflows import website_enquiry_required
from .analytics import record_usage
from .forms import CustomerEnquiryForm
from .models import Product, StaffEnquiry, EnquiryActivity
from .seo import seo_context


def _render(request, product, form, preview=False):
    template = 'shop/partials/enquiry_review.html' if preview else 'shop/partials/enquiry_form.html'
    if request.headers.get('HX-Request') != 'true':
        template = 'shop/enquiry.html'
    seo = seo_context(request)['seo']
    seo.update(title='Submit an enquiry | Flower Hut', robots='noindex, nofollow')
    response = render(request, template, {'product': product, 'form': form, 'preview': preview,
        'show_examples': settings.DEBUG, 'seo': seo})
    response['X-Robots-Tag'] = 'noindex, nofollow'
    return response


@never_cache
@website_enquiry_required
@vary_on_headers('HX-Request')
@require_http_methods(['GET', 'POST'])
def enquiry(request, code=None):
    product = get_object_or_404(Product, code=code, available=True) if code else None
    initial = {}
    if request.method == 'GET':
        token = str(uuid.uuid4())
        request.session['enquiry_tokens'] = (request.session.get('enquiry_tokens', []) + [token])[-10:]
        initial['submission_key'] = token
        if settings.DEBUG and request.GET.get('demo') in {'collection', 'delivery'}:
            delivery = request.GET['demo'] == 'delivery'
            initial.update(customer_name='Demo customer', customer_phone='2845648', quantity=1,
                preferred_date=timezone.localdate() + timedelta(days=7), fulfilment='delivery' if delivery else 'collection',
                delivery_area='Castries' if delivery else '', card_message='Happy birthday! Wishing you a lovely day.')
    form = CustomerEnquiryForm(request.POST if request.method == 'POST' else None, initial=initial)
    preview = request.method == 'POST' and form.is_valid() and request.POST.get('edit') != '1'
    if preview and not product and not form.cleaned_data.get('request_details'):
        form.add_error('request_details', 'Tell us what flowers you would like.')
        preview = False
    return _render(request, product, form, preview)


@never_cache
@website_enquiry_required
@require_POST
def submit_enquiry(request, code=None):
    product = get_object_or_404(Product, code=code, available=True) if code else None
    form = CustomerEnquiryForm(request.POST)
    if not form.is_valid():
        return _render(request, product, form)
    data = form.cleaned_data
    if not product and not data.get('request_details'):
        form.add_error('request_details', 'Tell us what flowers you would like.')
        return _render(request, product, form)
    key = str(data['submission_key'])
    if key not in request.session.get('enquiry_tokens', []):
        return HttpResponseBadRequest('This form has expired. Please open a new enquiry form.')
    with transaction.atomic():
        record = StaffEnquiry.objects.filter(submission_key=data['submission_key']).first()
        if record is None:
            recent = [stamp for stamp in request.session.get('enquiry_submissions', []) if stamp > timezone.now().timestamp() - 3600]
            if len(recent) >= 5:
                form.add_error(None, 'You have sent several enquiries recently. Please call Flower Hut for help.')
                return _render(request, product, form)
            record = StaffEnquiry.objects.create(
                submission_key=data['submission_key'], source='website', product=product,
                product_code=product.code if product else '', product_name=product.name if product else 'Custom arrangement',
                **{name: data[name] for name in ['customer_name', 'customer_phone', 'quantity', 'preferred_date', 'fulfilment', 'delivery_area', 'card_message', 'request_details']})
            EnquiryActivity.objects.create(enquiry=record, kind='created', body='Customer submitted this enquiry on the website. Availability and price are awaiting staff confirmation.')
            request.session['enquiry_submissions'] = recent + [timezone.now().timestamp()]
            record_usage(request, 'enquiry_submitted', record.product_code)
    request.session['enquiry_receipt'] = record.reference
    return redirect('shop:enquiry-received')


@never_cache
@website_enquiry_required
@require_safe
def enquiry_received(request):
    reference = request.session.get('enquiry_receipt')
    if not reference:
        return redirect('shop:catalogue')
    seo = seo_context(request)['seo']
    seo.update(title='Enquiry received | Flower Hut', robots='noindex, nofollow')
    return render(request, 'shop/enquiry_received.html', {'reference': reference, 'seo': seo})
