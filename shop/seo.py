import json
from urllib.parse import urljoin
from django.conf import settings
from django.urls import reverse
from django.utils.html import strip_tags
from django.utils.safestring import mark_safe

HOME_TITLE = 'Flower Hut | Flowers & Gift Arrangements in Saint Lucia'
HOME_DESCRIPTION = 'Find a thoughtful flower arrangement for birthdays, celebrations, romance and just because. Browse Flower Hut in Saint Lucia and submit an enquiry online or call us.'


def absolute(path='/'):
    return urljoin(settings.SITE_URL + '/', path)


def safe_schema(value):
    # Escape HTML delimiters before marking JSON as safe inside a script element.
    return mark_safe(json.dumps(value, ensure_ascii=True).translate({ord('<'): '\\u003C', ord('>'): '\\u003E', ord('&'): '\\u0026'}))


def seo_context(request):
    private = request.path.startswith(('/staff/', '/admin/'))
    return {'seo': {'title': HOME_TITLE, 'description': HOME_DESCRIPTION,
                    'canonical': absolute(request.path), 'image': absolute('/static/images/sunset.png'),
                    'robots': 'noindex, nofollow' if private else 'index, follow', 'type': 'website'}}


def homepage_seo(request, hero=None):
    data = seo_context(request)['seo']
    data.update(canonical=absolute('/'), robots='noindex, follow' if request.GET else 'index, follow')
    if hero and hero.image_url:
        data['image'] = absolute(hero.image_url)
    business = {'@type': 'Florist', '@id': absolute('/#business'), 'name': 'Flower Hut', 'url': absolute('/'), 'telephone': '+' + settings.STORE_PHONE, 'image': data['image'], 'areaServed': {'@type': 'Country', 'name': 'Saint Lucia'}}
    site = {'@type': 'WebSite', '@id': absolute('/#website'), 'url': absolute('/'), 'name': 'Flower Hut', 'publisher': {'@id': absolute('/#business')}, 'creator': {'@type': 'Organization', 'name': 'kingship', 'url': 'https://kingship.info'}}
    data['schema'] = safe_schema({'@context': 'https://schema.org', '@graph': [business, site]})
    return data


def product_seo(request, product):
    data = seo_context(request)['seo']
    data.update(title=f'{product.name} | Flower Hut Saint Lucia', description=' '.join(strip_tags(product.description).split())[:160], canonical=absolute(reverse('shop:product', args=[product.code])), type='product')
    if product.image_url:
        data['image'] = absolute(product.image_url)
    product_data = {'@type': 'Product', 'name': product.name, 'description': product.description, 'sku': product.code, 'url': data['canonical'], 'offers': {'@type': 'Offer', 'url': data['canonical'], 'priceCurrency': 'XCD', 'price': f'{product.price:.2f}', 'availability': 'https://schema.org/InStock' if product.available else 'https://schema.org/OutOfStock', 'seller': {'@type': 'Florist', 'name': 'Flower Hut', 'url': absolute('/')}}}
    if product.image_url:
        product_data['image'] = [data['image']]
    crumbs = {'@type': 'BreadcrumbList', 'itemListElement': [{'@type': 'ListItem', 'position': 1, 'name': 'All flowers', 'item': absolute('/')}, {'@type': 'ListItem', 'position': 2, 'name': product.name, 'item': data['canonical']}]}
    data['schema'] = safe_schema({'@context': 'https://schema.org', '@graph': [product_data, crumbs]})
    return data
