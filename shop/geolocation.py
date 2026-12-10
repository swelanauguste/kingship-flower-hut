"""Transient IP lookup against a local database; only location totals are stored."""
import ipaddress
from pathlib import Path
import maxminddb
from django.conf import settings


def _address(value):
    try:
        address = ipaddress.ip_address(value.strip())
        return address.ipv4_mapped if isinstance(address, ipaddress.IPv6Address) and address.ipv4_mapped else address
    except (ValueError, AttributeError):
        return None


def client_address(request):
    peer = _address(request.META.get('REMOTE_ADDR', ''))
    if peer is None:
        return None
    trusted = [ipaddress.ip_network(cidr.strip()) for cidr in settings.GEOIP_TRUSTED_PROXY_CIDRS]
    if any(peer in network for network in trusted):
        # Nginx overwrites this header after resolving its explicit trusted
        # proxy chain. Never consume arbitrary client-supplied X-Forwarded-For.
        candidate = _address(request.META.get('HTTP_X_FLOWER_HUNT_CLIENT_IP', ''))
    else:
        candidate = peer
    return candidate if candidate and candidate.is_global else None


def locate_request(request):
    unknown = {'country_code': '', 'country_name': '', 'city': '', 'status': 'unknown'}
    address = client_address(request)
    if address is None:
        return unknown
    try:
        # Opening per lookup avoids retaining IP cache keys and picks up an
        # atomically replaced monthly database without restarting the app.
        with maxminddb.open_database(str(settings.GEOIP_DATABASE_PATH)) as reader:
            result = reader.get(str(address)) or {}
        country = result.get('country', {})
        code = country.get('iso_code', '')
        name = country.get('names', {}).get('en', '')
        city = result.get('city', {}).get('names', {}).get('en', '')
        if not isinstance(code, str) or len(code) != 2 or not code.isascii() or not code.isalpha() or not isinstance(name, str) or not name:
            return unknown
        return {'country_code': code.upper(), 'country_name': name[:100], 'city': city[:150] if isinstance(city, str) else '', 'status': 'located'}
    except (OSError, ValueError, maxminddb.InvalidDatabaseError):
        return {**unknown, 'status': 'unavailable'}
