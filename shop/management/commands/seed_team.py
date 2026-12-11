import secrets

from django.conf import settings
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.core.management import call_command
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from shop.models import EnquiryActivity, Order, OrderActivity, StaffEnquiry


class Command(BaseCommand):
    help = 'Seed local demo manager/staff accounts and attributed workflow activity.'

    def handle(self, *args, **options):
        if not settings.DEBUG:
            raise CommandError('Demo team data can only be seeded with DJANGO_DEBUG=true.')
        manager_group = Group.objects.filter(name='Managers').first()
        if manager_group is None:
            raise CommandError('Run migrations before seeding the team.')
        accounts = [
            ('demo-manager', 'Demo Manager', True),
            ('demo-staff-anna', 'Demo Anna', False),
            ('demo-staff-jay', 'Demo Jay', False),
        ]
        User = get_user_model()
        # Refuse username collisions without changing any existing credentials or roles.
        for username, name, manager in accounts:
            existing = User.objects.filter(username=username).first()
            if existing and (existing.email != f'{username}@example.invalid' or existing.is_superuser):
                raise CommandError(f'{username} already exists outside this demo. No seed data changed.')
        credentials = []
        with transaction.atomic():
            call_command('seed_orders', stdout=self.stdout)
            members = {}
            for username, name, manager in accounts:
                member, created = User.objects.get_or_create(username=username, defaults={
                    'first_name': name, 'email': f'{username}@example.invalid',
                    'is_staff': True, 'is_active': True,
                })
                if created:
                    password = secrets.token_urlsafe(16)
                    member.set_password(password)
                    member.save(update_fields=['password'])
                    if manager:
                        member.groups.add(manager_group)
                    credentials.append((username, password))
                members[username] = member
                self.stdout.write(f'{"Added" if created else "Kept"} {username}')
            for index, enquiry in enumerate(StaffEnquiry.objects.filter(demo_key__startswith='staff-demo-').order_by('pk')):
                member = members['demo-staff-anna' if index % 2 == 0 else 'demo-staff-jay']
                # Attribute only untouched seed history; retain subsequent staff edits.
                StaffEnquiry.objects.filter(pk=enquiry.pk, created_by__isnull=True).update(created_by=member)
                EnquiryActivity.objects.filter(enquiry=enquiry, actor__isnull=True, body__startswith='Fictional local demo').update(actor=member)
                order = Order.objects.filter(enquiry=enquiry).first()
                if order:
                    Order.objects.filter(pk=order.pk, created_by__isnull=True).update(created_by=member)
                    OrderActivity.objects.filter(order=order, actor__isnull=True, body__startswith='Fictional').update(actor=member)
                    order.payments.filter(recorded_by__isnull=True, reference='DEMO ONLY').update(recorded_by=member)
        for username, password in credentials:
            self.stdout.write(f'Local demo sign-in: {username} / {password}')
        self.stdout.write('Existing account passwords, roles and workflow edits were preserved.')
