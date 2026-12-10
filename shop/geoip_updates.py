"""Install official DB-IP Lite snapshots without contacting an IP lookup API."""
import gzip
import hashlib
import json
import logging
import os
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from urllib.request import Request, urlopen
import maxminddb
from django.conf import settings

logger = logging.getLogger(__name__)


def database_status():
    path = Path(settings.GEOIP_DATABASE_PATH)
    try:
        with maxminddb.open_database(str(path)) as reader:
            built = datetime.fromtimestamp(reader.metadata().build_epoch, tz=timezone.utc)
        return {'available': True, 'release': built.strftime('%Y-%m'), 'stale': (datetime.now(timezone.utc) - built).days > 62}
    except (OSError, ValueError, maxminddb.InvalidDatabaseError):
        return {'available': False, 'release': '', 'stale': False}


def update_database(archive=None):
    path = Path(settings.GEOIP_DATABASE_PATH)
    month = datetime.now(timezone.utc).strftime('%Y-%m')
    current = database_status()
    if archive is None and current['available'] and current['release'] == month:
        return False
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=path.parent) as work:
        work = Path(work)
        compressed = Path(archive) if archive else work / 'download.gz'
        if archive is None:
            url = f'https://download.db-ip.com/free/dbip-city-lite-{month}.mmdb.gz'
            request = Request(url, headers={'User-Agent': 'FlowerHunt-GeoIP-Updater/1.0'})
            with urlopen(request, timeout=30) as response, compressed.open('wb') as output:
                total = 0
                while chunk := response.read(1024 * 1024):
                    total += len(chunk)
                    if total > 150 * 1024 * 1024:
                        raise ValueError('Unexpected GeoIP download size')
                    output.write(chunk)
        candidate = work / 'City.mmdb'
        digest = hashlib.sha256()
        with gzip.open(compressed, 'rb') as source, candidate.open('wb') as output:
            total = 0
            while chunk := source.read(1024 * 1024):
                total += len(chunk)
                if total > 500 * 1024 * 1024:
                    raise ValueError('Unexpected GeoIP database size')
                digest.update(chunk)
                output.write(chunk)
        with maxminddb.open_database(str(candidate)) as reader:
            metadata = reader.metadata()
            if 'city' not in metadata.database_type.lower() or not isinstance(reader.get('1.1.1.1'), dict):
                raise ValueError('Not a valid city database')
            release = datetime.fromtimestamp(metadata.build_epoch, tz=timezone.utc).strftime('%Y-%m')
        os.chmod(candidate, 0o644)
        candidate.replace(path)
        # This manifest describes the dataset; it contains no visitor data.
        manifest = work / 'manifest.json'
        manifest.write_text(json.dumps({'provider': 'DB-IP Lite', 'license': 'CC BY 4.0', 'release': release, 'sha256': digest.hexdigest(), 'updated_at': datetime.now(timezone.utc).isoformat()}))
        manifest.replace(path.with_suffix('.json'))
    return True


def refresh_if_needed():
    try:
        return update_database()
    except (OSError, ValueError, maxminddb.InvalidDatabaseError):
        logger.warning('GeoIP update failed; the existing local database was preserved.')
        return False
