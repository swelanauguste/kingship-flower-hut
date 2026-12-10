import time
from django.core.management.base import BaseCommand
from django.utils import timezone
from shop.monitoring import probe_store, prune_insights
from shop.geoip_updates import refresh_if_needed


class Command(BaseCommand):
    help = 'Probe the public HTTPS storefront and database health endpoint every minute.'

    def add_arguments(self, parser):
        parser.add_argument('--once', action='store_true')

    def handle(self, *args, **options):
        last_pruned = None
        while True:
            result = probe_store()
            self.stdout.write(f'{result.checked_at.isoformat()} {"UP" if result.healthy else "DOWN"} {result.duration_ms}ms {result.detail}')
            today = timezone.localdate()
            if today != last_pruned:
                prune_insights()
                refresh_if_needed()
                last_pruned = today
            if options['once']:
                return
            time.sleep(60)
