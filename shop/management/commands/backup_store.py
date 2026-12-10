import os
import sqlite3
import tarfile
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from django.conf import settings
from django.core.management.base import BaseCommand, CommandError


class Command(BaseCommand):
    help = 'Create an online SQLite backup and an archive of uploaded photos.'

    def add_arguments(self, parser):
        parser.add_argument('--directory', default='/backups')

    def handle(self, *args, **options):
        database = Path(settings.DATABASES['default']['NAME'])
        if not database.is_file():
            raise CommandError('The store database does not exist.')
        directory = Path(options['directory']).resolve()
        directory.mkdir(parents=True, exist_ok=True, mode=0o700)
        filename = 'flower-hunt-' + datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ') + '.tar.gz'
        archive = directory / filename
        partial = archive.with_suffix('.partial')
        try:
            with tempfile.TemporaryDirectory(dir=directory) as work:
                snapshot = Path(work) / 'db.sqlite3'
                # SQLite's backup API is safe while the application is running,
                # including if WAL mode is enabled in a future deployment.
                with sqlite3.connect(f'{database.resolve().as_uri()}?mode=ro', uri=True) as source, sqlite3.connect(snapshot) as target:
                    source.backup(target)
                    if target.execute('PRAGMA integrity_check').fetchone()[0] != 'ok':
                        raise CommandError('The database snapshot failed its integrity check.')
                with partial.open('xb') as output:
                    os.chmod(partial, 0o600)
                    with tarfile.open(fileobj=output, mode='w:gz') as bundle:
                        bundle.add(snapshot, arcname='db.sqlite3')
                        if settings.MEDIA_ROOT.is_dir():
                            bundle.add(settings.MEDIA_ROOT, arcname='media')
                partial.replace(archive)
        except Exception:
            partial.unlink(missing_ok=True)
            raise
        self.stdout.write(f'Backup created: {archive}')
