from django.contrib import messages
from django.contrib.admin.views.decorators import staff_member_required
from django.core.paginator import Paginator
from django.db import transaction
from django.db.models import Count, F, Q
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_http_methods, require_POST, require_safe
from django.views.decorators.vary import vary_on_headers
from .workflows import staff_workflow_required
from .forms import StaffEnquiryForm, StaffEnquiryNoteForm, StaffEnquiryStatusForm
from .models import EnquiryActivity, StaffEnquiry

CLOSED = [StaffEnquiry.Status.COMPLETED, StaffEnquiry.Status.CANCELLED]


@never_cache
@staff_member_required(login_url='shop:staff-login')
@staff_workflow_required
@require_safe
@vary_on_headers('HX-Request')
def enquiry_list(request):
    records = StaffEnquiry.objects.all()
    today = timezone.localdate()
    query = request.GET.get('q', '').strip()[:120]
    status = request.GET.get('status', 'open')
    if status not in {'all', 'open', *StaffEnquiry.Status.values}:
        status = 'open'
    due = request.GET.get('due', '')
    if status == 'open':
        records = records.exclude(status__in=CLOSED).filter(order__isnull=True)
    elif status != 'all':
        records = records.filter(status=status)
    if due in {'today', 'overdue'}:
        records = records.exclude(status__in=CLOSED).filter(order__isnull=True)
        records = records.filter(preferred_date=today) if due == 'today' else records.filter(preferred_date__lt=today)
    if query:
        condition = Q(customer_name__icontains=query) | Q(customer_phone__icontains=query) | Q(product_code__icontains=query) | Q(product_name__icontains=query)
        number = query.upper().removeprefix('ENQ-')
        if number.isascii() and number.isdigit() and len(number) <= 18:
            condition |= Q(pk=int(number))
        records = records.filter(condition)
    page = Paginator(records.order_by(F('preferred_date').asc(nulls_last=True), '-updated_at', '-pk'), 20).get_page(request.GET.get('page'))
    counts = dict(StaffEnquiry.objects.values('status').annotate(total=Count('pk')).values_list('status', 'total'))
    open_records = StaffEnquiry.objects.exclude(status__in=CLOSED).filter(order__isnull=True)
    def page_url(number):
        params = request.GET.copy()
        params['page'] = number
        return reverse('shop:staff-enquiries') + '?' + params.urlencode()
    context = {'page': page, 'query': query, 'status': status, 'due': due, 'statuses': StaffEnquiry.Status.choices,
               'open_count': open_records.count(), 'today_count': open_records.filter(preferred_date=today).count(),
               'overdue_count': open_records.filter(preferred_date__lt=today).count(), 'completed_count': counts.get('completed', 0),
               'previous_url': page_url(page.previous_page_number()) if page.has_previous() else '',
               'next_url': page_url(page.next_page_number()) if page.has_next() else ''}
    template = 'shop/staff/partials/enquiry_list.html' if request.headers.get('HX-Request') == 'true' else 'shop/staff/enquiries.html'
    return render(request, template, context)


def _detail_context(record, note_form=None):
    return {'enquiry': record, 'status_form': StaffEnquiryStatusForm(initial={'status': record.status, 'revision': record.revision}),
            'note_form': note_form or StaffEnquiryNoteForm(), 'activity': record.activity.select_related('actor')}


@never_cache
@staff_member_required(login_url='shop:staff-login')
@staff_workflow_required
@require_safe
def enquiry_detail(request, pk):
    record = get_object_or_404(StaffEnquiry.objects.select_related('product', 'created_by', 'updated_by'), pk=pk)
    return render(request, 'shop/staff/enquiry_detail.html', _detail_context(record))


@never_cache
@staff_member_required(login_url='shop:staff-login')
@staff_workflow_required
@require_http_methods(['GET', 'POST'])
def enquiry_form(request, pk=None):
    record = get_object_or_404(StaffEnquiry, pk=pk) if pk is not None else None
    if request.method == 'POST':
        with transaction.atomic():
            if pk is not None:
                record = get_object_or_404(StaffEnquiry.objects.select_for_update(), pk=pk)
            original_product = record.product_id if record else None
            original_status = record.get_status_display() if record else None
            form = StaffEnquiryForm(request.POST, instance=record)
            if form.is_valid():
                if record and form.cleaned_data['revision'] != record.revision:
                    form.add_error(None, 'Another staff member changed this enquiry. Reload the saved enquiry before editing again; your changes have not been saved.')
                else:
                    saved = form.save(commit=False)
                    if saved.product_id and (pk is None or original_product != saved.product_id):
                        saved.product_code, saved.product_name = saved.product.code, saved.product.name
                    elif not saved.product_id and (not saved.product_name or original_product is not None):
                        saved.product_code, saved.product_name = '', 'Custom arrangement'
                    saved.updated_by = request.user
                    if pk is None:
                        saved.created_by = request.user
                    else:
                        saved.revision += 1
                    saved.save()
                    changed = [form.fields[name].label or name.replace('_', ' ').capitalize() for name in form.changed_data if name != 'revision']
                    body = f'Manual enquiry recorded as {saved.get_status_display()}.' if pk is None else 'Updated: ' + ', '.join(changed) + '.' if changed else 'Enquiry reviewed and saved.'
                    if pk is not None and 'status' in form.changed_data:
                        body += f' Status: {original_status} → {saved.get_status_display()}.'
                    EnquiryActivity.objects.create(enquiry=saved, actor=request.user, kind='created' if pk is None else 'updated', body=body)
                    messages.success(request, f'{saved.reference} {"recorded" if pk is None else "updated"}.')
                    return redirect('shop:staff-enquiry-detail', pk=saved.pk)
    else:
        form = StaffEnquiryForm(instance=record)
    return render(request, 'shop/staff/enquiry_form.html', {'form': form, 'enquiry': record})


@never_cache
@staff_member_required(login_url='shop:staff-login')
@staff_workflow_required
@require_POST
def enquiry_status(request, pk):
    form = StaffEnquiryStatusForm(request.POST)
    with transaction.atomic():
        record = get_object_or_404(StaffEnquiry.objects.select_for_update(), pk=pk)
        if not form.is_valid():
            messages.error(request, 'Choose a valid status and try again.')
        elif form.cleaned_data['revision'] != record.revision:
            messages.error(request, 'This enquiry changed while you were viewing it. Check the latest details and try again. The status was not changed.')
        elif record.status != form.cleaned_data['status']:
            previous = record.get_status_display()
            record.status = form.cleaned_data['status']
            record.revision += 1
            record.updated_by = request.user
            record.save(update_fields=['status', 'revision', 'updated_by', 'updated_at'])
            EnquiryActivity.objects.create(enquiry=record, actor=request.user, kind='status', body=f'{previous} → {record.get_status_display()}')
            messages.success(request, f'{record.reference} is now {record.get_status_display().lower()}.')
    return redirect('shop:staff-enquiry-detail', pk=pk)


@never_cache
@staff_member_required(login_url='shop:staff-login')
@staff_workflow_required
@require_POST
def enquiry_note(request, pk):
    form = StaffEnquiryNoteForm(request.POST)
    with transaction.atomic():
        record = get_object_or_404(StaffEnquiry.objects.select_for_update(), pk=pk)
        if form.is_valid():
            EnquiryActivity.objects.create(enquiry=record, actor=request.user, kind='note', body=form.cleaned_data['body'])
            record.revision += 1
            record.updated_by = request.user
            record.save(update_fields=['revision', 'updated_by', 'updated_at'])
            messages.success(request, 'Staff note added.')
            return redirect('shop:staff-enquiry-detail', pk=pk)
    return render(request, 'shop/staff/enquiry_detail.html', _detail_context(record, note_form=form))
