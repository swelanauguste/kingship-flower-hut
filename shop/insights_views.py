import shutil
from datetime import timedelta, datetime, timezone as datetime_timezone
from pathlib import Path
from django.conf import settings
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.db.models import Q, Sum, Max
from django.shortcuts import render
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.vary import vary_on_headers
from .models import LocationDaily, MonitorCheck, Product, RequestDaily, UsageDaily
from .geoip_updates import database_status


@never_cache
@login_required(login_url='shop:staff-login')
@vary_on_headers('HX-Request')
def insights(request):
    if not request.user.is_active or not request.user.is_superuser:
        raise PermissionDenied
    days = {'7': 7, '30': 30, '90': 90}.get(request.GET.get('days'), 30)
    today = timezone.localdate()
    start = today - timedelta(days=days - 1)
    usage = UsageDaily.objects.filter(day__gte=start)
    locations = LocationDaily.objects.filter(day__gte=start)
    location_count = locations.aggregate(total=Sum('count', default=0))['total']
    page_events = ['catalogue_view', 'product_view', 'privacy_view']
    view_count = usage.filter(event__in=page_events).aggregate(total=Sum('count', default=0))['total']
    totals = dict(usage.values('event').annotate(total=Sum('count')).values_list('event', 'total'))
    daily = {row['day']: row['total'] for row in usage.filter(event__in=page_events).values('day').annotate(total=Sum('count'))}
    maximum = max(daily.values(), default=1) or 1
    series = [{'day': start + timedelta(days=index), 'count': daily.get(start + timedelta(days=index), 0), 'height': round(daily.get(start + timedelta(days=index), 0) / maximum * 100)} for index in range(days)]
    popular = list(
        usage.exclude(product_code='').values('product_code').annotate(
            views=Sum('count', filter=Q(event='product_view'), default=0),
            whatsapp_clicks=Sum('count', filter=Q(event='whatsapp_product'), default=0),
            enquiry_submissions=Sum('count', filter=Q(event='enquiry_submitted'), default=0),
        ).order_by('-views', '-enquiry_submissions', '-whatsapp_clicks')[:10]
    )
    names = dict(Product.objects.values_list('code', 'name'))
    for row in popular:
        row['name'] = names.get(row['product_code'], 'Removed flower')
    requests = RequestDaily.objects.filter(day__gte=start)
    request_totals = requests.aggregate(count=Sum('count', default=0), duration=Sum('total_ms', default=0), slowest=Max('max_ms', default=0))
    routes = list(requests.values('route').annotate(total_requests=Sum('count'), duration=Sum('total_ms'), errors=Sum('count', filter=Q(status_code__gte=500), default=0)).order_by('-total_requests')[:10])
    for row in routes:
        row['average_ms'] = round(row['duration'] / row['total_requests'], 1)
    checks = MonitorCheck.objects.filter(checked_at__gte=timezone.now() - timedelta(days=days))
    check_count = checks.count()
    latest = MonitorCheck.objects.first()
    stale = bool(latest and latest.checked_at < timezone.now() - timedelta(minutes=3))
    uptime = round(checks.filter(healthy=True).count() / check_count * 100, 2) if check_count else None
    backup_files = list(Path('/backups').glob('flower-hunt-*.tar.gz'))
    newest_backup = max(backup_files, key=lambda path: path.stat().st_mtime) if backup_files else None
    backup_time = datetime.fromtimestamp(newest_backup.stat().st_mtime, tz=datetime_timezone.utc) if newest_backup else None
    database_dir = Path(settings.DATABASES['default']['NAME']).parent
    storage = shutil.disk_usage(database_dir) if database_dir.exists() else None
    context = {
        'days': days, 'start': start, 'today': today, 'series': series,
        'views': view_count, 'enquiry_submissions': totals.get('enquiry_submitted', 0),
        'whatsapp_clicks': totals.get('whatsapp_general', 0) + totals.get('whatsapp_product', 0),
        'searches': totals.get('catalogue_search', 0), 'filters': totals.get('catalogue_filter', 0),
        'popular': popular, 'sources': usage.filter(event__in=page_events).values('source').annotate(total=Sum('count')).order_by('-total'),
        'devices': usage.filter(event__in=page_events).values('device').annotate(total=Sum('count')).order_by('-total'),
        'request_count': request_totals['count'], 'average_ms': round(request_totals['duration'] / request_totals['count'], 1) if request_totals['count'] else None,
        'server_errors': requests.filter(status_code__gte=500).aggregate(total=Sum('count', default=0))['total'],
        'client_errors': requests.filter(status_code__gte=400, status_code__lt=500).aggregate(total=Sum('count', default=0))['total'],
        'routes': routes, 'latest_check': latest, 'stale_check': stale, 'uptime': uptime, 'check_count': check_count,
        'recent_checks': checks[:20], 'backup_time': backup_time, 'disk_free_gb': round(storage.free / (1024 ** 3), 1) if storage else None,
        'insights_enabled': settings.INSIGHTS_ENABLED,
        'location_count': location_count, 'pre_location_views': max(0, view_count - location_count),
        'countries': locations.values('country_code', 'country_name').annotate(total=Sum('count')).order_by('-total'),
        'cities': locations.filter(status='located').exclude(city='').values('country_name', 'city').annotate(total=Sum('count')).order_by('-total')[:15],
        'unknown_locations': locations.exclude(status='located').aggregate(total=Sum('count', default=0))['total'],
        'geoip_database': database_status(),
    }
    template = 'shop/staff/partials/insights.html' if request.headers.get('HX-Request') == 'true' else 'shop/staff/insights.html'
    return render(request, template, context)
