"""Public HTTPS probes; no Docker socket or external monitoring account."""
import json
import socket
from datetime import timedelta
from time import perf_counter
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen
from django.conf import settings
from django.utils import timezone
from .models import LocationDaily, MonitorCheck, RequestDaily, UsageDaily


def probe_store():
    started = perf_counter()
    status = None
    healthy = False
    detail = ''
    try:
        for path in ['/healthz/', '/']:
            request = Request(settings.SITE_URL + path, headers={'User-Agent': 'FlowerHuntMonitor/1.0'})
            with urlopen(request, timeout=15) as response:
                status = response.status
                body = response.read(1024 * 1024)
                if status != 200:
                    detail = 'Unexpected HTTP status'
                    break
                if path == '/healthz/' and json.loads(body) != {'status': 'ok'}:
                    detail = 'Database health check failed'
                    break
                if path == '/' and b'data-storefront="flower-hunt"' not in body:
                    detail = 'Expected storefront content missing'
                    break
        else:
            healthy = True
    except HTTPError as error:
        status = error.code
        detail = 'Public endpoint returned an HTTP error'
    except (TimeoutError, socket.timeout):
        detail = 'Public endpoint timed out'
    except URLError:
        detail = 'Public connection or TLS failed'
    except (ValueError, OSError):
        detail = 'Public endpoint returned an invalid response'
    return MonitorCheck.objects.create(checked_at=timezone.now(), healthy=healthy, duration_ms=round((perf_counter() - started) * 1000), status_code=status, detail=detail)


def prune_insights():
    cutoff = timezone.now() - timedelta(days=settings.INSIGHTS_RETENTION_DAYS)
    MonitorCheck.objects.filter(checked_at__lt=cutoff).delete()
    RequestDaily.objects.filter(day__lte=timezone.localdate(cutoff)).delete()
    UsageDaily.objects.filter(day__lte=timezone.localdate(cutoff)).delete()
    LocationDaily.objects.filter(day__lte=timezone.localdate(cutoff)).delete()
