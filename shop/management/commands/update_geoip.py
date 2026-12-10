from django.core.management.base import BaseCommand, CommandError
from shop.geoip_updates import database_status, update_database


class Command(BaseCommand):
    help = 'Install the current official DB-IP Lite city database for offline lookups.'

    def add_arguments(self, parser):
        parser.add_argument('--archive', help='Install a previously downloaded official .mmdb.gz file.')
        parser.add_argument('--allow-stale', action='store_true', help='Continue using an existing database if a download fails.')

    def handle(self, *args, **options):
        try:
            updated = update_database(archive=options['archive'])
        except Exception as error:
            if options['allow_stale'] and database_status()['available']:
                self.stderr.write('GeoIP refresh failed; retaining the existing database.')
                return
            raise CommandError('Could not install the city database; existing data was preserved.') from error
        status = database_status()
        self.stdout.write(f'GeoIP database {"installed" if updated else "current"}: DB-IP Lite {status["release"]}')
