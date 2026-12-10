from decimal import Decimal
import uuid
from django.conf import settings
from django.core.management import call_command
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from shop.models import StaffEnquiry, EnquiryActivity, Order, OrderActivity, Payment


class Command(BaseCommand):
    help = 'Seed fictional local orders: unpaid, deposit and paid. Existing orders are preserved.'

    def handle(self, *args, **options):
        if not settings.DEBUG:
            raise CommandError('Demo orders can only be seeded with DJANGO_DEBUG=true.')
        call_command('seed_staff_enquiries', stdout=self.stdout)
        with transaction.atomic():
            for key, status, paid in [('confirmed', 'preparing', '50.00'), ('ready', 'ready', '425.00'), ('birthday', 'confirmed', '0.00')]:
                enquiry = StaffEnquiry.objects.get(demo_key='staff-demo-' + key)
                order, created = Order.objects.get_or_create(enquiry=enquiry, defaults={
                    **{name: getattr(enquiry, name) for name in ['customer_name', 'customer_phone', 'product_code', 'product_name', 'quantity', 'preferred_date', 'fulfilment', 'card_message', 'request_details']},
                    'delivery_address': 'Fictional demo delivery address, Castries' if enquiry.fulfilment == 'delivery' else '',
                    'agreed_total': enquiry.quoted_total if enquiry.quoted_total is not None else Decimal('170.00'),
                    'status': status,
                })
                if created:
                    OrderActivity.objects.create(order=order, body=f'Fictional local demo order from {enquiry.reference}. No customer has been contacted.')
                    if Decimal(paid):
                        Payment.objects.create(order=order, amount=paid, method='cash', received_on=order.preferred_date if order.preferred_date <= enquiry.created_at.date() else enquiry.created_at.date(),
                            reference='DEMO ONLY', note='Fictional sample. No money received.', submission_key=uuid.uuid4())
                        OrderActivity.objects.create(order=order, body=f'Fictional sample payment EC${paid}. No money received.')
                    EnquiryActivity.objects.create(enquiry=enquiry, kind='updated', body=f'Fictional local demo converted to {order.reference}.')
                self.stdout.write(f'{"Added" if created else "Kept"} {order.reference} · fictional demo')
