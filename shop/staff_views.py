from django.contrib import messages
from django.contrib.admin.views.decorators import staff_member_required
from django.contrib.auth import logout
from django.contrib.auth.views import LoginView
from django.db.models import Q
from django.http import HttpResponseBadRequest, HttpResponseForbidden
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse_lazy
from django.views.decorators.http import require_POST, require_http_methods
from django.views.decorators.cache import never_cache
from django.views.decorators.vary import vary_on_headers
from .forms import ProductForm, StaffAuthenticationForm
from .models import Product, StoreSettings


class StaffLoginView(LoginView):
    template_name = 'shop/staff/login.html'
    authentication_form = StaffAuthenticationForm
    next_page = reverse_lazy('shop:staff-products')


@staff_member_required(login_url='shop:staff-login')
@require_POST
def staff_logout(request):
    logout(request)
    return redirect('shop:staff-login')


@never_cache
@staff_member_required(login_url='shop:staff-login')
@require_http_methods(['GET', 'POST'])
def staff_store_settings(request):
    if not request.user.is_superuser:
        return HttpResponseForbidden('Only a superuser can change store features.')

    if request.method == 'POST':
        action = request.POST.get('workflows')
        if action not in ('enable', 'disable'):
            return HttpResponseBadRequest('Choose whether to enable or disable in-app workflows.')
        enabled = action == 'enable'
        StoreSettings.objects.update_or_create(pk=1, defaults={'workflows_enabled': enabled})
        messages.success(request, 'In-app workflows enabled.' if enabled else 'In-app workflows disabled.')
        return redirect('shop:staff-store-settings')

    return render(request, 'shop/staff/store_settings.html')


@never_cache
@staff_member_required(login_url='shop:staff-login')
@vary_on_headers('HX-Request')
def staff_products(request):
    query = request.GET.get('q', '').strip()[:120]
    products = Product.objects.all()
    if query:
        products = products.filter(Q(name__icontains=query) | Q(code__icontains=query))
    template = 'shop/staff/partials/products.html' if request.headers.get('HX-Request') == 'true' else 'shop/staff/products.html'
    return render(request, template, {'products': products, 'query': query})


@never_cache
@staff_member_required(login_url='shop:staff-login')
@require_http_methods(['GET', 'POST'])
def staff_product_form(request, pk=None):
    product = get_object_or_404(Product, pk=pk) if pk is not None else None
    form = ProductForm(request.POST if request.method == 'POST' else None, request.FILES or None, instance=product)
    if request.method == 'POST' and form.is_valid():
        saved = form.save()
        messages.success(request, f'{saved.name} ({saved.code}) {"updated" if product else "created"}.')
        return redirect('shop:staff-products')
    return render(request, 'shop/staff/product_form.html', {'form': form, 'product': product})


@never_cache
@staff_member_required(login_url='shop:staff-login')
@require_http_methods(['GET', 'POST'])
def staff_product_delete(request, pk):
    product = get_object_or_404(Product, pk=pk)
    if request.method == 'POST':
        name, code = product.name, product.code
        product.delete()
        messages.success(request, f'{name} ({code}) deleted.')
        return redirect('shop:staff-products')
    return render(request, 'shop/staff/product_confirm_delete.html', {'product': product})
