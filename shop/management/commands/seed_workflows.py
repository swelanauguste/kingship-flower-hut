from datetime import timedelta
from decimal import Decimal
from uuid import NAMESPACE_URL, uuid5

from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.utils import timezone

from shop.models import EnquiryActivity, Order, OrderActivity, Payment, Product, StaffEnquiry


class Command(BaseCommand):
    help = 'Seed local enquiries, order stages, payments, staff progress and photo-pending flowers.'

    def handle(self, *args, **options):
        if not settings.DEBUG:
            raise CommandError('Demo workflows can only be seeded with DJANGO_DEBUG=true.')
        with transaction.atomic():
            call_command('seed_team', stdout=self.stdout)
            User = get_user_model()
            staff = [User.objects.get(username='demo-staff-anna'), User.objects.get(username='demo-staff-jay')]
            manager = User.objects.get(username='demo-manager')
            today = timezone.localdate()
            flowers = []
            for name, price, occasion in [
                ('Demo — Pastel Garden Bouquet', '125.00', 'birthday'),
                ('Demo — Classic Rose Wrap', '200.00', 'love'),
                ('Demo — Celebration Basket', '300.00', 'celebration'),
            ]:
                flower, _ = Product.objects.get_or_create(name=name, defaults={
                    'description': 'Fictional placeholder arrangement for local testing. Photo pending; final flowers and details to be confirmed.',
                    'price': Decimal(price), 'occasion': occasion, 'label': 'Photo pending',
                    'display_order': 50, 'available': True,
                })
                flowers.append(flower)
            samples = [
                ('new', 'Awaiting follow-up', None, 3, []),
                ('overdue', 'Overdue follow-up', None, -1, []),
                ('confirmed', 'Confirmed unpaid collection', 'confirmed', 2, []),
                ('preparing', 'Preparing with deposit', 'preparing', 1, ['50.00']),
                ('ready', 'Ready and fully paid', 'ready', 0, ['100.00', '100.00']),
                ('completed', 'Completed and fully paid', 'completed', -1, ['300.00']),
                ('cancelled', 'Cancelled before payment', 'cancelled', 1, []),
            ]
            for index, (key, title, stage, offset, amounts) in enumerate(samples):
                member = staff[index % 2]
                flower = flowers[index % len(flowers)]
                enquiry, created = StaffEnquiry.objects.get_or_create(demo_key='workflow-demo-' + key, defaults={
                    'customer_name': 'Demo customer — ' + title, 'product': flower,
                    'product_code': flower.code, 'product_name': flower.name,
                    'preferred_date': today + timedelta(days=offset), 'fulfilment': 'collection',
                    'status': 'confirmed' if stage else 'new', 'quoted_total': flower.price,
                    'request_details': 'Fictional workflow sample. No real customer, reservation or money received.',
                    'created_by': member, 'updated_by': member,
                })
                if not created:
                    self.stdout.write(f'Kept {enquiry.reference} · {title}')
                    continue
                EnquiryActivity.objects.create(enquiry=enquiry, actor=member, kind='created', body='Fictional demo: enquiry recorded and customer preferences reviewed.')
                EnquiryActivity.objects.create(enquiry=enquiry, actor=member, kind='note', body='Fictional demo: follow up on collection arrangements.' if not stage else 'Fictional demo: availability and agreed total checked for this sample.')
                if stage:
                    order = Order.objects.create(enquiry=enquiry,
                        **{name: getattr(enquiry, name) for name in ['customer_name', 'product_code', 'product_name', 'quantity', 'preferred_date', 'fulfilment', 'card_message', 'request_details']},
                        agreed_total=flower.price, status=stage, created_by=member)
                    EnquiryActivity.objects.create(enquiry=enquiry, actor=member, kind='updated', body=f'Fictional demo converted to {order.reference}.')
                    OrderActivity.objects.create(order=order, actor=member, body='Fictional demo: order confirmed. No real customer has been contacted.')
                    stages = ['preparing', 'ready', 'completed']
                    if stage in stages:
                        for progress in stages[:stages.index(stage) + 1]:
                            OrderActivity.objects.create(order=order, actor=member, body=f'Fictional demo: {Order.Status(progress).label}. Preparation progress recorded by staff.')
                    elif stage == 'cancelled':
                        OrderActivity.objects.create(order=order, actor=member, body='Fictional demo: cancelled because the sample customer no longer needs the arrangement. No payment received.')
                    for payment_index, amount in enumerate(amounts):
                        payment = Payment.objects.create(order=order, amount=Decimal(amount),
                            method='cash' if payment_index == 0 else 'bank', received_on=today,
                            reference=f'DEMO-WORKFLOW-{key.upper()}-{payment_index + 1}',
                            note='Fictional receipt for local testing. No money received.', recorded_by=member,
                            submission_key=uuid5(NAMESPACE_URL, f'flower-hut/workflow-demo/{key}/{payment_index}'))
                        OrderActivity.objects.create(order=order, actor=member, body=f'Fictional sample payment #{payment.pk}: EC${payment.amount:.2f}, {payment.get_method_display()}. No money received.')
                    OrderActivity.objects.create(order=order, actor=manager, body='Fictional demo: manager reviewed staff progress and payment records.')
                self.stdout.write(f'Added {enquiry.reference} · {title}')
        self.stdout.write('Demo workflows ready. Existing records, photos and staff edits preserved.')
