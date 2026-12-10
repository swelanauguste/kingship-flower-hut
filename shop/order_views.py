import uuid
from django.contrib import messages
from django.contrib.admin.views.decorators import staff_member_required
from django.core.exceptions import PermissionDenied
from django.core.paginator import Paginator
from django.db import transaction
from django.db.models import Q
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_http_methods, require_POST, require_safe
from .forms import OrderConfirmationForm, OrderStatusForm, PaymentForm, PaymentVoidForm
from .models import EnquiryActivity, StaffEnquiry, Order, OrderActivity, Payment, PaymentVoid


def _context(order, payment_form=None, status_form=None):
    return {'order': order, 'payment_form': payment_form or PaymentForm(initial={'received_on': timezone.localdate(), 'revision': order.revision, 'submission_key': uuid.uuid4()}),
        'status_form': status_form or OrderStatusForm(initial={'status': order.status, 'revision': order.revision}),
        'payments': order.payments.select_related('recorded_by', 'void__approved_by'), 'activity': order.activity.select_related('actor')}


@never_cache
@staff_member_required(login_url='shop:staff-login')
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
@require_http_methods(['GET', 'POST'])
def convert_enquiry(request, pk):
    with transaction.atomic():
        enquiry = get_object_or_404(StaffEnquiry.objects.select_for_update(), pk=pk)
        existing = Order.objects.filter(enquiry=enquiry).first()
        if existing:
            return redirect('shop:staff-order-detail', pk=existing.pk)
        form = OrderConfirmationForm(request.POST if request.method == 'POST' else None, initial={
            'revision': enquiry.revision, 'agreed_total': enquiry.quoted_total,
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
                    **{name: data[name] for name in ['agreed_total', 'preferred_date', 'fulfilment', 'delivery_address']})
                OrderActivity.objects.create(order=order, actor=request.user, body=f'Confirmed from {enquiry.reference}. Agreed total EC${order.agreed_total:.2f}. Availability and arrangements confirmed.')
                enquiry.status = 'confirmed'
                enquiry.revision += 1
                enquiry.updated_by = request.user
                enquiry.save(update_fields=['status', 'revision', 'updated_by', 'updated_at'])
                EnquiryActivity.objects.create(enquiry=enquiry, actor=request.user, kind='updated', body=f'Converted to {order.reference}. Preparation and payments are tracked on the order.')
                messages.success(request, f'{order.reference} confirmed.')
                return redirect('shop:staff-order-detail', pk=order.pk)
    return render(request, 'shop/staff/order_confirm.html', {'enquiry': enquiry, 'form': form})


@never_cache
@staff_member_required(login_url='shop:staff-login')
@require_safe
def order_detail(request, pk):
    return render(request, 'shop/staff/order_detail.html', _context(get_object_or_404(Order.objects.select_related('enquiry'), pk=pk)))


@never_cache
@staff_member_required(login_url='shop:staff-login')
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
