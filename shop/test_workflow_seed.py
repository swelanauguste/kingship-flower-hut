from io import StringIO

from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import TestCase, override_settings

from .models import EnquiryActivity, Order, OrderActivity, Payment, Product, StaffEnquiry


class WorkflowSeedTests(TestCase):
    @override_settings(DEBUG=False)
    def test_production_refusal_before_any_data_changes(self):
        with self.assertRaises(CommandError):
            call_command('seed_workflows', stdout=StringIO())
        self.assertFalse(Product.objects.exists())
        self.assertFalse(get_user_model().objects.exists())

    @override_settings(DEBUG=True)
    def test_demo_coverage_and_reseeding_preserves_edits(self):
        call_command('seed_workflows', stdout=StringIO())
        enquiries = StaffEnquiry.objects.filter(demo_key__startswith='workflow-demo-')
        orders = Order.objects.filter(enquiry__in=enquiries)
        self.assertEqual(enquiries.count(), 7)
        self.assertEqual(orders.count(), 5)
        self.assertEqual(set(orders.values_list('status', flat=True)), set(Order.Status.values))
        self.assertEqual({o.payment_status for o in orders}, {'Paid', 'Part paid', 'Unpaid'})
        self.assertEqual(Payment.objects.filter(order__in=orders).count(), 4)
        for order in orders:
            self.assertGreaterEqual(order.balance, 0)
            self.assertTrue(order.created_by.is_staff)
            self.assertFalse(order.activity.filter(actor__isnull=True).exists())
        for payment in Payment.objects.filter(order__in=orders):
            self.assertTrue(payment.recorded_by.is_staff)
            payment.full_clean()
        placeholders = Product.objects.filter(name__startswith='Demo — ')
        self.assertEqual(placeholders.count(), 3)
        for flower in placeholders:
            self.assertFalse(flower.image_url)
            self.assertContains(self.client.get(f'/flowers/{flower.code}/'), 'Photo pending')
        order = orders.get(status='preparing')
        order.status = 'completed'
        order.save()
        flower = placeholders.first()
        flower.description = 'Edited by staff'
        flower.reference_image = 'images/sunshine.png'
        flower.save()
        models = [Product, StaffEnquiry, Order, Payment, EnquiryActivity, OrderActivity]
        counts = [model.objects.count() for model in models]
        passwords = dict(get_user_model().objects.values_list('pk', 'password'))
        call_command('seed_workflows', stdout=StringIO())
        self.assertEqual(counts, [model.objects.count() for model in models])
        self.assertEqual(passwords, dict(get_user_model().objects.values_list('pk', 'password')))
        order.refresh_from_db()
        flower.refresh_from_db()
        self.assertEqual(order.status, 'completed')
        self.assertEqual(flower.description, 'Edited by staff')
        self.assertTrue(flower.image_url)
