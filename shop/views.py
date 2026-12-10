from django.db.models import Q
from django.shortcuts import get_object_or_404, render, redirect
from django.views.decorators.vary import vary_on_headers
from django.db import connection
from django.http import JsonResponse, HttpResponse
from django.views.decorators.http import require_safe
from .models import Product
from .seo import homepage_seo, product_seo, absolute
from django.conf import settings
from django.urls import reverse


@require_safe
def healthcheck(request):
    try:
        with connection.cursor() as cursor:
            cursor.execute('SELECT 1 FROM shop_product LIMIT 1')
    except Exception:
        return JsonResponse({'status': 'unavailable'}, status=503)
    return JsonResponse({'status': 'ok'})

@vary_on_headers('HX-Request')
def catalogue(request):
    products = Product.objects.all()
    query = request.GET.get('q', '').strip()[:120]
    occasion = request.GET.get('occasion', '')
    sort = request.GET.get('sort', 'featured')
    if query:
        products = products.filter(Q(name__icontains=query) | Q(code__icontains=query) | Q(description__icontains=query))
    if occasion in Product.Occasion.values:
        products = products.filter(occasion=occasion)
    if sort in ['price-low', 'price-high']:
        products = products.order_by('price' if sort == 'price-low' else '-price', 'id')
    context = {'products': products, 'query': query, 'occasion': occasion, 'sort': sort, 'occasions': Product.Occasion.choices, 'hero': Product.objects.filter(featured=True, available=True).first()}
    context['seo'] = homepage_seo(request, context['hero'])
    template = 'shop/partials/catalogue.html' if request.headers.get('HX-Request') == 'true' else 'shop/home.html'
    return render(request, template, context)

def product_detail(request, code):
    product = get_object_or_404(Product, code=code)
    return render(request, 'shop/product.html', {'product': product, 'related': Product.objects.exclude(pk=product.pk)[:3], 'seo': product_seo(request, product)})


@require_safe
def whatsapp_product(request, code):
    # Keep saved legacy links useful, without opening external messaging.
    product = get_object_or_404(Product, code=code, available=True)
    response = redirect(product.enquiry_url)
    response['Cache-Control'] = 'no-store'
    return response


@require_safe
def whatsapp_general(request):
    response = redirect('shop:general-enquiry')
    response['Cache-Control'] = 'no-store'
    return response


@require_safe
def robots(request):
    content = 'User-agent: *\nAllow: /\nDisallow: /staff/\nDisallow: /admin/\nDisallow: /go/\nDisallow: /healthz/\nSitemap: ' + absolute('/sitemap.xml') + '\n'
    return HttpResponse(content, content_type='text/plain; charset=utf-8')


@require_safe
def sitemap(request):
    urls = [absolute('/'), absolute(reverse('shop:privacy'))]
    urls.extend(absolute(reverse('shop:product', args=[code])) for code in Product.objects.values_list('code', flat=True))
    return render(request, 'shop/sitemap.xml', {'urls': urls}, content_type='application/xml')


@require_safe
def privacy(request):
    return render(request, 'shop/privacy.html', {'seo': {'title': 'Privacy & Site Usage | Flower Hut', 'description': 'How Flower Hut uses anonymous site statistics, essential cookies and customer enquiries.', 'canonical': absolute('/privacy/'), 'robots': 'index, follow', 'type': 'website'}})
