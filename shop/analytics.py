"""Small, first-party aggregates. No visitor IDs, raw IPs, or search text."""
import logging
from time import perf_counter
from urllib.parse import urlsplit
from django.conf import settings
from django.db import DatabaseError, models, transaction
from django.db.models import F
from django.db.models.functions import Greatest
from django.utils import timezone
from .models import LocationDaily, RequestDaily, UsageDaily
from .geolocation import locate_request

logger = logging.getLogger(__name__)
BOT_MARKERS = ('bot', 'spider', 'crawler', 'curl/', 'wget/', 'python-', 'headless', 'flowerhuntmonitor')


def can_track_usage(request, *, include_staff=False):
    agent = request.META.get('HTTP_USER_AGENT', '').lower()
    return (settings.INSIGHTS_ENABLED and bool(agent)
            and not any(marker in agent for marker in BOT_MARKERS)
            and request.META.get('HTTP_DNT') != '1'
            and request.META.get('HTTP_SEC_GPC') != '1'
            and (include_staff or not getattr(request.user, 'is_staff', False)))


def dimensions(request):
    agent = request.META.get('HTTP_USER_AGENT', '').lower()
    device = 'Tablet' if 'ipad' in agent or ('android' in agent and 'mobile' not in agent) else 'Mobile' if 'mobile' in agent or 'iphone' in agent else 'Desktop'
    try:
        host = (urlsplit(request.META.get('HTTP_REFERER', '')).hostname or '').lower()
    except ValueError:
        host = ''
    source = 'Direct / unknown'
    if host:
        if host == urlsplit(settings.SITE_URL).hostname:
            source = 'Within the store'
        elif host in {'google.com', 'www.google.com', 'google.lc', 'www.google.lc'}:
            source = 'Google'
        elif host == 'bing.com' or host.endswith('.bing.com'):
            source = 'Bing'
        elif host == 'facebook.com' or host.endswith('.facebook.com'):
            source = 'Facebook'
        elif host == 'instagram.com' or host.endswith('.instagram.com'):
            source = 'Instagram'
        elif host == 'whatsapp.com' or host.endswith('.whatsapp.com'):
            source = 'WhatsApp'
        else:
            source = 'Other websites'
    return {'source': source, 'device': device}


def record_usage(request, event, product_code='', *, include_staff=False):
    if not can_track_usage(request, include_staff=include_staff):
        return
    key = {'day': timezone.localdate(), 'event': event, 'product_code': product_code, **dimensions(request)}
    location = locate_request(request) if event in {'catalogue_view', 'product_view', 'privacy_view'} else None
    try:
        with transaction.atomic():
            row, _ = UsageDaily.objects.get_or_create(**key)
            UsageDaily.objects.filter(pk=row.pk).update(count=F('count') + 1)
            if location is not None:
                place, _ = LocationDaily.objects.get_or_create(day=key['day'], **location)
                LocationDaily.objects.filter(pk=place.pk).update(count=F('count') + 1)
    except DatabaseError:
        logger.warning('A usage aggregate could not be saved.')


class InsightsMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        started = perf_counter()
        response = self.get_response(request)
        match = request.resolver_match
        route = match.view_name if match else 'unmatched'
        if request.path.startswith(('/staff/', '/admin/')) or response.status_code >= 400:
            response['X-Robots-Tag'] = 'noindex, nofollow'
        if not settings.INSIGHTS_ENABLED or request.path in ('/healthz/', '/robots.txt', '/sitemap.xml') or request.path.startswith(('/static/', '/media/')) or 'flowerhuntmonitor' in request.META.get('HTTP_USER_AGENT', '').lower():
            return response
        elapsed = round((perf_counter() - started) * 1000, 2)
        try:
            with transaction.atomic():
                row, _ = RequestDaily.objects.get_or_create(day=timezone.localdate(), route=route[:100], status_code=response.status_code)
                RequestDaily.objects.filter(pk=row.pk).update(count=F('count') + 1, total_ms=F('total_ms') + elapsed, max_ms=Greatest(F('max_ms'), models.Value(elapsed)))
        except DatabaseError:
            logger.warning('A request aggregate could not be saved.')
        if request.method == 'GET' and response.status_code == 200:
            if route == 'shop:catalogue':
                if request.headers.get('HX-Request') == 'true':
                    record_usage(request, 'catalogue_search' if request.GET.get('q', '').strip() else 'catalogue_filter')
                else:
                    record_usage(request, 'catalogue_view')
            elif route == 'shop:product':
                record_usage(request, 'product_view', match.kwargs['code'])
            elif route == 'shop:privacy':
                record_usage(request, 'privacy_view')
        return response
