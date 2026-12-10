from datetime import timedelta
from django.conf import settings
from django.core.management import call_command
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.utils import timezone
from shop.models import EnquiryActivity, Product, StaffEnquiry


class Command(BaseCommand):
    help = 'Add clearly labelled fictional enquiries for local staff workflow testing.'

    def handle(self, *args, **options):
        if not settings.DEBUG:
            raise CommandError('Demo enquiries can only be seeded with DJANGO_DEBUG=true.')
        call_command('seed_products', stdout=self.stdout)
        today = timezone.localdate()
        samples = [
            ('birthday', 'Demo customer — Birthday collection', 'FH-002', 'new', 7, 'collection', '', None, 'Happy birthday! Wishing you a lovely day.'),
            ('confirmed', 'Demo customer — Sunshine surprise', 'FH-001', 'confirmed', 2, 'delivery', 'Castries', '165.00', 'A little sunshine, just for you.'),
            ('ready', 'Demo customer — Roses ready', 'FH-003', 'ready', 0, 'collection', '', '425.00', 'Thank you for everything.'),
            ('completed', 'Demo customer — Completed celebration', 'FH-004', 'completed', -2, 'collection', '', '165.00', ''),
            ('cancelled', 'Demo customer — Cancelled request', 'FH-002', 'cancelled', -1, 'collection', '', None, ''),
            ('overdue', 'Demo customer — Follow-up needed', None, 'new', -1, 'collection', '', None, ''),
        ]
        with transaction.atomic():
            for key, name, code, status, offset, fulfilment, area, total, card in samples:
                product = Product.objects.get(code=code) if code else None
                record, created = StaffEnquiry.objects.get_or_create(demo_key='staff-demo-' + key, defaults={
                    'customer_name': name, 'product': product, 'product_code': code or '',
                    'product_name': product.name if product else 'Custom arrangement',
                    'preferred_date': today + timedelta(days=offset), 'status': status, 'fulfilment': fulfilment,
                    'delivery_area': area, 'quoted_total': total, 'card_message': card,
                    'request_details': 'Fictional local demo. Custom pink bouquet; contact customer to confirm details.' if not product else 'Fictional local demo. Use this record to try status updates, notes and editing.',
                })
                if created:
                    EnquiryActivity.objects.create(enquiry=record, kind='created', body=f'Fictional local demo recorded as {record.get_status_display()}. No customer has been contacted.')
                self.stdout.write(f'{"Added" if created else "Kept"} {record.reference} · {name}')
