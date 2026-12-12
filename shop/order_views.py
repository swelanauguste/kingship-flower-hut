import uuid
from urllib.parse import urlencode

from django.conf import settings
from django.contrib import messages
from django.contrib.admin.views.decorators import staff_member_required
from django.core.exceptions import PermissionDenied
from django.core.paginator import Paginator
from django.db import transaction
from django.db.models import Q
from django.http import HttpResponseNotFound, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.utils.formats import date_format
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_http_methods, require_POST, require_safe
from .seo import absolute
from .workflows import staff_workflow_required, workflows_enabled
from .forms import OrderConfirmationForm, OrderStatusForm, PaymentForm, PaymentVoidForm
from .models import EnquiryActivity, StaffEnquiry, Order, OrderActivity, Payment, PaymentVoid


def _context(order, payment_form=None, status_form=None):
    return {'order': order, 'payment_form': payment_form or PaymentForm(initial={'received_on': timezone.localdate(), 'revision': order.revision, 'submission_key': uuid.uuid4()}),
        'status_form': status_form or OrderStatusForm(initial={'status': order.status, 'revision': order.revision}),
        'payments': order.payments.select_related('recorded_by', 'void__approved_by'), 'activity': order.activity.select_related('actor')}


def _confirmation_result(request, order, *, created=False):
    order_url = reverse('shop:staff-order-detail', args=[order.pk])
    if request.method == 'POST' and request.headers.get('Accept') == 'application/json':
        draft = _whatsapp_confirmation_url(request, order) if created and order.whatsapp_number else None
        return JsonResponse({'order_url': order_url, 'whatsapp_url': draft})
    return redirect(order_url)


@never_cache
@require_safe
def order_tracking(request, token):
    if not workflows_enabled(request):
        return HttpResponseNotFound('Order tracking is unavailable.')
    order = get_object_or_404(
        Order.objects.only('status', 'preferred_date', 'fulfilment'),
        tracking_token=token,
    )
    response = render(request, 'shop/order_tracking.html', {
        'reference': order.reference,
        'status': order.get_status_display(),
        'preferred_date': order.preferred_date,
        'fulfilment': order.get_fulfilment_display(),
        'cancelled': order.status == Order.Status.CANCELLED,
        'seo': {'title': 'Order status | Flower Hut', 'robots': 'noindex, nofollow'},
    })
    response['X-Robots-Tag'] = 'noindex, nofollow'
    response['Referrer-Policy'] = 'no-referrer'
    return response


@never_cache
@staff_member_required(login_url='shop:staff-login')
@staff_workflow_required
@require_safe
def order_list(request):
    orders = Order.objects.select_related('enquiry')
    query = request.GET.get('q', '').strip()[:120]
    status = request.GET.get('status', 'open')
    if status == 'open':
        orders = orders.exclude(status__in=['completed', 'cancelled'])
    elif status in Order.Status.values:
        orders = orders.filter(status=status)
    if query:
        condition = Q(customer_name__icontains=query) | Q(product_code__icontains=query) | Q(product_name__icontains=query)
        number = query.upper().removeprefix('ORD-')
        if number.isascii() and number.isdigit() and len(number) <= 18:
            condition |= Q(pk=int(number))
        orders = orders.filter(condition)
    payment = request.GET.get('payment', '')
    # Aggregate in the database so payment filters also paginate correctly.
    from django.db.models import Sum, DecimalField, Value, F
    from django.db.models.functions import Coalesce
    orders = orders.annotate(received=Coalesce(Sum('payments__amount', filter=Q(payments__void__isnull=True)), Value(0), output_field=DecimalField()))
    if payment == 'owed':
        orders = orders.filter(received__lt=F('agreed_total'))
    elif payment == 'paid':
        orders = orders.filter(received=F('agreed_total'))
    return render(request, 'shop/staff/orders.html', {'page': Paginator(orders.order_by('preferred_date', '-pk'), 20).get_page(request.GET.get('page')),
        'query': query, 'status': status, 'payment': payment, 'statuses': Order.Status.choices})


@never_cache
@staff_member_required(login_url='shop:staff-login')
@staff_workflow_required
@require_http_methods(['GET', 'POST'])
def convert_enquiry(request, pk):
    with transaction.atomic():
        enquiry = get_object_or_404(StaffEnquiry.objects.select_for_update(), pk=pk)
        existing = Order.objects.filter(enquiry=enquiry).first()
        if existing:
            return _confirmation_result(request, existing)
        form = OrderConfirmationForm(request.POST if request.method == 'POST' else None, initial={
            'revision': enquiry.revision,
            'flowers_subtotal': enquiry.quoted_total if enquiry.fulfilment == StaffEnquiry.Fulfilment.COLLECTION else None,
            'preferred_date': enquiry.preferred_date, 'fulfilment': enquiry.fulfilment, 'delivery_address': enquiry.delivery_area})
        if request.method == 'POST' and form.is_valid():
            if enquiry.status in ['cancelled', 'completed']:
                form.add_error(None, 'Reopen this enquiry before confirming an order.')
            elif form.cleaned_data['revision'] != enquiry.revision:
                form.add_error(None, 'The enquiry changed. Reload and check the latest details.')
            elif not enquiry.customer_phone:
                form.add_error(None, 'Add the customer’s phone number to the enquiry first.')
            else:
                data = form.cleaned_data
                order = Order.objects.create(enquiry=enquiry, created_by=request.user,
                    **{name: getattr(enquiry, name) for name in ['customer_name', 'customer_phone', 'product_code', 'product_name', 'quantity', 'card_message', 'request_details']},
                    **{name: data[name] for name in ['agreed_total', 'preferred_date', 'fulfilment', 'delivery_address', 'delivery_fee']})
                OrderActivity.objects.create(order=order, actor=request.user, body=f'Confirmed from {enquiry.reference}. Agreed total EC${order.agreed_total:.2f}. Availability and arrangements confirmed.')
                enquiry.status = 'confirmed'
                enquiry.revision += 1
                enquiry.updated_by = request.user
                enquiry.save(update_fields=['status', 'revision', 'updated_by', 'updated_at'])
                EnquiryActivity.objects.create(enquiry=enquiry, actor=request.user, kind='updated', body=f'Converted to {order.reference}. Preparation and payments are tracked on the order.')
                messages.success(request, f'{order.reference} confirmed.')
                return _confirmation_result(request, order, created=True)
    return render(request, 'shop/staff/order_confirm.html', {'enquiry': enquiry, 'form': form})


@never_cache
@staff_member_required(login_url='shop:staff-login')
@staff_workflow_required
@require_safe
def order_detail(request, pk):
    return render(request, 'shop/staff/order_detail.html', _context(get_object_or_404(Order.objects.select_related('enquiry'), pk=pk)))


@never_cache
@staff_member_required(login_url='shop:staff-login')
@staff_workflow_required
@require_POST
def order_whatsapp_confirmation(request, pk):
    order = get_object_or_404(Order, pk=pk)
    number = order.whatsapp_number
    if order.status == Order.Status.CANCELLED or not number:
        messages.error(request, 'Check the order status and customer’s international phone number before opening WhatsApp.')
        return redirect('shop:staff-order-detail', pk=pk)

    response = redirect(_whatsapp_confirmation_url(request, order))
    response['Referrer-Policy'] = 'no-referrer'
    return response


def _whatsapp_confirmation_url(request, order):
    tracking_url = request.build_absolute_uri(order.tracking_path) if settings.DEBUG else absolute(order.tracking_path)
    received = order.paid_total
    balance = order.agreed_total - received
    date = date_format(order.preferred_date, 'j F Y')
    lines = [
        f'Hi {order.customer_name}, Flower Hut has confirmed your order {order.reference}.',
        f'Flowers: {order.product_name} × {order.quantity}',
        f'{order.get_fulfilment_display()}: {date}',
    ]
    if order.delivery_fee is not None:
        lines.extend([
            f'Flowers subtotal: EC${order.flowers_subtotal:.2f}',
            f'Delivery fee: EC${order.delivery_fee:.2f}',
        ])
    lines.extend([
        f'Agreed total: EC${order.agreed_total:.2f}',
        f'Payment received: EC${received:.2f}',
        f'Balance due: EC${balance:.2f}',
        '',
        f'Track your order: {tracking_url}',
    ])
    query = urlencode({'text': '\n'.join(lines)})
    return f'https://wa.me/{order.whatsapp_number}?{query}'


@never_cache
@staff_member_required(login_url='shop:staff-login')
@staff_workflow_required
@require_POST
def order_status(request, pk):
    form = OrderStatusForm(request.POST)
    with transaction.atomic():
        order = get_object_or_404(Order.objects.select_for_update(), pk=pk)
        if form.is_valid():
            data = form.cleaned_data
            if data['revision'] != order.revision:
                form.add_error(None, 'This order changed. Reload before updating its status.')
            elif order.status in ['completed', 'cancelled'] and data['status'] != order.status:
                form.add_error(None, 'Closed orders cannot be reopened. Record a new enquiry for new arrangements.')
            else:
                if order.status != data['status']:
                    previous = order.get_status_display()
                    order.status = data['status']
                    order.revision += 1
                    order.save(update_fields=['status', 'revision'])
                    OrderActivity.objects.create(order=order, actor=request.user, body=f'{previous} → {order.get_status_display()}. {data["reason"]}')
                elif data['reason']:
                    order.revision += 1
                    order.save(update_fields=['revision'])
                    OrderActivity.objects.create(order=order, actor=request.user, body=f'Staff note: {data["reason"]}')
                return redirect('shop:staff-order-detail', pk=pk)
    return render(request, 'shop/staff/order_detail.html', _context(order, status_form=form))


@never_cache
@staff_member_required(login_url='shop:staff-login')
@staff_workflow_required
@require_POST
def record_payment(request, pk):
    form = PaymentForm(request.POST)
    with transaction.atomic():
        order = get_object_or_404(Order.objects.select_for_update(), pk=pk)
        if form.is_valid():
            data = form.cleaned_data
            existing = Payment.objects.filter(submission_key=data['submission_key']).first()
            if existing and existing.order_id == pk:
                return redirect('shop:staff-order-detail', pk=pk)
            if existing:
                form.add_error(None, 'This payment form was already used. Reload the order.')
            elif data['revision'] != order.revision:
                form.add_error(None, 'This order changed. Reload and check the payments before recording another.')
            elif order.status == 'cancelled':
                form.add_error(None, 'Payments cannot be recorded against a cancelled order.')
            elif data['amount'] > order.balance:
                form.add_error('amount', 'This exceeds the outstanding balance. Check the amount received.')
            else:
                payment = form.save(commit=False)
                payment.order = order
                payment.recorded_by = request.user
                payment.submission_key = data['submission_key']
                payment.save()
                order.revision += 1
                order.save(update_fields=['revision'])
                OrderActivity.objects.create(order=order, actor=request.user, body=f'Payment #{payment.pk}: EC${payment.amount:.2f}, {payment.get_method_display()}, received {payment.received_on.isoformat()}.')
                messages.success(request, 'Payment recorded. No money was collected by this website.')
                return redirect('shop:staff-order-detail', pk=pk)
    return render(request, 'shop/staff/order_detail.html', _context(order, payment_form=form))


@never_cache
@staff_member_required(login_url='shop:staff-login')
@staff_workflow_required
@require_http_methods(['GET', 'POST'])
def void_payment(request, pk):
    if not request.user.is_superuser:
        raise PermissionDenied
    with transaction.atomic():
        payment = get_object_or_404(Payment.objects.select_related('order'), pk=pk)
        order = Order.objects.select_for_update().get(pk=payment.order_id)
        form = PaymentVoidForm(request.POST if request.method == 'POST' else None, initial={'revision': order.revision})
        if request.method == 'POST' and form.is_valid():
            if form.cleaned_data['revision'] != order.revision:
                form.add_error(None, 'The order changed. Reload before correcting the payment.')
            elif PaymentVoid.objects.filter(payment=payment).exists():
                form.add_error(None, 'This payment has already been voided.')
            else:
                PaymentVoid.objects.create(payment=payment, approved_by=request.user, reason=form.cleaned_data['reason'])
                order.revision += 1
                order.save(update_fields=['revision'])
                OrderActivity.objects.create(order=order, actor=request.user, body=f'Payment #{payment.pk} voided as a recording error: {form.cleaned_data["reason"]}. Original payment retained; this is not a refund.')
                return redirect('shop:staff-order-detail', pk=order.pk)
    return render(request, 'shop/staff/payment_void.html', {'payment': payment, 'form': form})
