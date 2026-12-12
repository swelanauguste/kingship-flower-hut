from django.contrib import messages
from django.contrib.admin.views.decorators import staff_member_required
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.core.exceptions import PermissionDenied
from django.core.paginator import Paginator
from django.db import transaction
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_http_methods, require_safe

from .workflows import staff_workflow_required
from .forms import StaffAccountForm
from .models import EnquiryActivity, OrderActivity


def _require_manager(user):
    if not user.has_perm('shop.manage_staff'):
        raise PermissionDenied


@never_cache
@staff_member_required(login_url='shop:staff-login')
@staff_workflow_required
@require_safe
def team(request):
    _require_manager(request.user)
    members = get_user_model().objects.filter(is_staff=True).order_by('username')
    page = Paginator(members, 25).get_page(request.GET.get('page'))
    for member in page:
        member.has_perm_manager = member.has_perm('shop.manage_staff')
    return render(request, 'shop/staff/team.html', {
        'page': page,
    })


@never_cache
@staff_member_required(login_url='shop:staff-login')
@staff_workflow_required
@require_http_methods(['GET', 'POST'])
def add_staff(request):
    _require_manager(request.user)
    form = StaffAccountForm(
        request.POST if request.method == 'POST' else None,
        can_create_manager=request.user.is_superuser,
    )
    if request.method == 'POST' and form.is_valid():
        with transaction.atomic():
            member = form.save(commit=False)
            member.is_staff = True
            member.is_active = True
            member.is_superuser = False
            member.save()
            if request.user.is_superuser and form.cleaned_data.get('role') == 'manager':
                member.groups.add(Group.objects.get(name='Managers'))
        messages.success(request, f'Staff account {member.username} created.')
        return redirect('shop:staff-team')
    return render(request, 'shop/staff/staff_account_form.html', {'form': form})


@never_cache
@staff_member_required(login_url='shop:staff-login')
@staff_workflow_required
@require_safe
def staff_progress(request, pk):
    _require_manager(request.user)
    member = get_object_or_404(get_user_model(), pk=pk, is_staff=True)
    enquiries = EnquiryActivity.objects.filter(actor=member).select_related('enquiry')
    orders = OrderActivity.objects.filter(actor=member).select_related('order')
    return render(request, 'shop/staff/staff_progress.html', {
        'member': member,
        'enquiry_count': enquiries.values('enquiry_id').distinct().count(),
        'order_count': orders.values('order_id').distinct().count(),
        'enquiry_page': Paginator(enquiries, 20).get_page(request.GET.get('enquiries_page')),
        'order_page': Paginator(orders, 20).get_page(request.GET.get('orders_page')),
    })
