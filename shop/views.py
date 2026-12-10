from django.db.models import Q
from django.shortcuts import get_object_or_404, render
from django.views.decorators.vary import vary_on_headers
from django.db import connection
from django.http import JsonResponse
from django.views.decorators.http import require_safe
from .models import Product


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
    template = 'shop/partials/catalogue.html' if request.headers.get('HX-Request') == 'true' else 'shop/home.html'
    return render(request, template, context)

def product_detail(request, code):
    product = get_object_or_404(Product, code=code)
    return render(request, 'shop/product.html', {'product': product, 'related': Product.objects.exclude(pk=product.pk)[:3]})
