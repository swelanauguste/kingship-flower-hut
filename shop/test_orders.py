import uuid
from datetime import timedelta
from decimal import Decimal
from io import StringIO
from urllib.parse import parse_qs, urlsplit
from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.test import Client, TestCase, override_settings
from django.utils import timezone
from django.utils.formats import date_format
from .models import StaffEnquiry, Product, Order, Payment, PaymentVoid, EnquiryActivity, StoreSettings


class OrderWorkflowTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        StoreSettings.objects.create(workflows_enabled=True)
        call_command('seed_products', stdout=StringIO())
        User = get_user_model()
        cls.staff = User.objects.create_user('orders-staff', is_staff=True)
        cls.owner = User.objects.create_superuser('orders-owner', password=None)
        cls.customer = User.objects.create_user('orders-customer')
        cls.product = Product.objects.get(code='FH-002')

    def setUp(self):
        self.client.force_login(self.staff)
        self.enquiry = StaffEnquiry.objects.create(customer_name='Order test customer', customer_phone='+17585550101', product=self.product,
            product_code=self.product.code, product_name=self.product.name, quantity=2, card_message='A private card', preferred_date=timezone.localdate(), quoted_total=Decimal('340'))

    def confirmation(self, **changes):
        return {'revision': self.enquiry.revision, 'flowers_subtotal': '350.00', 'preferred_date': timezone.localdate().isoformat(),
            'fulfilment': 'collection', 'availability_confirmed': 'on', **changes}

    def convert(self):
        response = self.client.post(f'/staff/enquiries/{self.enquiry.pk}/confirm/', self.confirmation())
        self.assertEqual(response.status_code, 302)
        return Order.objects.get(enquiry=self.enquiry)

    def payment(self, order, **changes):
        return {'revision': order.revision, 'submission_key': str(uuid.uuid4()), 'amount': '100', 'method': 'cash',
            'received_on': timezone.localdate().isoformat(), 'reference': 'Paper receipt 1', 'note': 'Deposit received in shop', **changes}

    def test_conversion_is_once_only_and_preserves_agreement(self):
        order = self.convert()
        self.assertEqual(order.agreed_total, Decimal('350'))
        self.assertEqual(order.customer_name, self.enquiry.customer_name)
        self.assertEqual(order.quantity, 2)
        self.assertEqual(order.status, 'confirmed')
        self.assertEqual(order.payment_status, 'Unpaid')
        self.assertEqual(order.created_by, self.staff)
        self.assertIn('Confirmed from', order.activity.get().body)
        self.client.post(f'/staff/enquiries/{self.enquiry.pk}/confirm/', self.confirmation(flowers_subtotal='1'))
        self.assertEqual(Order.objects.count(), 1)
        self.enquiry.product_name = 'Changed later'
        self.enquiry.quoted_total = 1
        self.enquiry.save()
        self.product.delete()
        order.refresh_from_db()
        self.assertEqual(order.product_name, 'Birthday Wishes')
        self.assertEqual(order.agreed_total, Decimal('350'))
        self.assertContains(self.client.get(f'/staff/orders/{order.pk}/'), 'A private card')
        self.assertEqual(self.client.get('/staff/enquiries/').context['open_count'], 0)

    def test_conversion_requires_agreement_address_phone_and_fresh_revision(self):
        url = f'/staff/enquiries/{self.enquiry.pk}/confirm/'
        for changes in [{'availability_confirmed': ''}, {'fulfilment': 'delivery'}, {'flowers_subtotal': '-1'}, {'revision': 99}]:
            self.assertEqual(self.client.post(url, self.confirmation(**changes)).status_code, 200)
            self.assertFalse(Order.objects.exists())
        self.enquiry.customer_phone = ''
        self.enquiry.save()
        self.assertContains(self.client.post(url, self.confirmation()), 'phone number')
        self.assertFalse(Order.objects.exists())

    def test_delivery_fee_is_added_to_the_order_payment_balance_and_whatsapp_draft(self):
        confirm_url = f'/staff/enquiries/{self.enquiry.pk}/confirm/'
        data = self.confirmation(
            fulfilment='delivery', delivery_address='Example address, Soufrière', delivery_fee='42.75',
        )
        self.assertEqual(self.client.post(confirm_url, data).status_code, 302)
        order = Order.objects.get(enquiry=self.enquiry)
        self.assertEqual(order.delivery_fee, Decimal('42.75'))
        self.assertEqual(order.flowers_subtotal, Decimal('350.00'))
        self.assertEqual(order.agreed_total, Decimal('392.75'))
        base_url = f'/staff/orders/{order.pk}/'
        self.assertEqual(self.client.post(base_url + 'payments/', self.payment(order)).status_code, 302)
        self.assertEqual(order.balance, Decimal('292.75'))
        self.assertContains(self.client.get(base_url), 'Delivery fee EC$42.75')

        location = self.client.post(base_url + 'whatsapp/').url
        message = parse_qs(urlsplit(location).query)['text'][0]
        self.assertIn('Flowers subtotal: EC$350.00', message)
        self.assertIn('Delivery fee: EC$42.75', message)
        self.assertIn('Agreed total: EC$392.75', message)
        self.assertIn('Balance due: EC$292.75', message)

    def test_delivery_fee_validation_accepts_free_delivery_and_ignores_fee_for_collection(self):
        confirm_url = f'/staff/enquiries/{self.enquiry.pk}/confirm/'
        data = self.confirmation(fulfilment='delivery', delivery_address='Example delivery address')
        for changes in ({'delivery_fee': ''}, {'delivery_fee': '-1'}, {'delivery_fee': '0.001'},
                        {'delivery_fee': '10', 'flowers_subtotal': '9999999.99'}):
            with self.subTest(changes=changes):
                self.assertEqual(self.client.post(confirm_url, {**data, **changes}).status_code, 200)
                self.assertFalse(Order.objects.exists())

        self.assertEqual(self.client.post(confirm_url, {**data, 'delivery_fee': '0'}).status_code, 302)
        order = Order.objects.get(enquiry=self.enquiry)
        self.assertEqual(order.delivery_fee, Decimal('0.00'))
        self.assertEqual(order.agreed_total, Decimal('350.00'))

        collection = StaffEnquiry.objects.create(
            customer_name='Collection customer', product_name='Custom arrangement', customer_phone='+17585550102',
        )
        response = self.client.post(
            f'/staff/enquiries/{collection.pk}/confirm/', self.confirmation(delivery_fee='35', revision=1),
        )
        self.assertEqual(response.status_code, 302)
        self.assertIsNone(collection.order.delivery_fee)
        self.assertEqual(collection.order.agreed_total, Decimal('350.00'))

    def test_whatsapp_confirmation_uses_latest_balance_and_agreed_details(self):
        order = self.convert()
        url = f'/staff/orders/{order.pk}/whatsapp/'
        self.assertContains(self.client.get(f'/staff/orders/{order.pk}/'), 'Send order confirmation on WhatsApp')
        self.assertEqual(self.client.get(url).status_code, 405)
        self.client.post(f'/staff/orders/{order.pk}/payments/', self.payment(order))

        response = self.client.post(url)
        destination = urlsplit(response.url)
        self.assertEqual((destination.scheme, destination.netloc, destination.path), ('https', 'wa.me', '/17585550101'))
        message = parse_qs(destination.query)['text'][0]
        self.assertIn(order.reference, message)
        self.assertIn('Birthday Wishes × 2', message)
        self.assertIn(f"Collection: {date_format(order.preferred_date, 'j F Y')}", message)
        self.assertIn('Agreed total: EC$350.00', message)
        self.assertIn('Payment received: EC$100.00', message)
        self.assertIn('Balance due: EC$250.00', message)
        self.assertNotIn('A private card', message)
        self.assertNotIn('Paper receipt 1', message)
        self.assertIn('no-store', response.headers['Cache-Control'])
        self.assertContains(
            self.client.get(f'/staff/orders/{order.pk}/'),
            f'action="{url}" target="_blank" rel="noopener"',
        )

    @override_settings(DEBUG=False, SITE_URL='https://flower-hut.kingship.info')
    def test_confirming_an_order_provides_whatsapp_draft_with_tracking_link_once(self):
        url = f'/staff/enquiries/{self.enquiry.pk}/confirm/'
        headers = {'HTTP_ACCEPT': 'application/json'}
        invalid = self.client.post(url, self.confirmation(availability_confirmed=''), **headers)
        self.assertContains(invalid, 'id="order-confirmation-form"')
        self.assertFalse(Order.objects.exists())

        result = self.client.post(url, self.confirmation(), **headers).json()
        order = Order.objects.get(enquiry=self.enquiry)
        self.assertEqual(result['order_url'], f'/staff/orders/{order.pk}/')
        destination = urlsplit(result['whatsapp_url'])
        self.assertEqual((destination.netloc, destination.path), ('wa.me', '/17585550101'))
        draft = parse_qs(destination.query)['text'][0]
        self.assertIn(f'Track your order: https://flower-hut.kingship.info{order.tracking_path}', draft)
        self.assertIsNone(self.client.post(url, self.confirmation(), **headers).json()['whatsapp_url'])
        self.assertEqual(Order.objects.count(), 1)

    def test_tracking_link_shows_live_status_without_customer_details(self):
        order = self.convert()
        self.assertContains(self.client.get(f'/staff/orders/{order.pk}/'), order.tracking_path)
        visitor = Client()
        response = visitor.get(order.tracking_path)
        self.assertContains(response, order.reference)
        self.assertContains(response, 'Confirmed')
        self.assertContains(response, 'Collection date')
        self.assertNotContains(response, order.customer_name)
        self.assertNotContains(response, order.customer_phone)
        self.assertNotContains(response, order.card_message)
        self.assertIn('no-store', response.headers['Cache-Control'])
        self.assertIn('noindex', response.headers['X-Robots-Tag'])
        self.assertEqual(response.headers['Referrer-Policy'], 'no-referrer')

        response = self.client.post(
            f'/staff/orders/{order.pk}/status/', {'status': 'ready', 'revision': order.revision},
        )
        self.assertEqual(response.status_code, 302)
        self.assertContains(visitor.get(order.tracking_path), 'Ready')
        self.assertEqual(visitor.get(f'/track/{uuid.uuid4()}/').status_code, 404)

        StoreSettings.objects.update(workflows_enabled=False)
        self.assertEqual(visitor.get(order.tracking_path).status_code, 404)

    def test_whatsapp_confirmation_requires_staff_enabled_workflows_and_a_valid_order(self):
        order = self.convert()
        detail_url = f'/staff/orders/{order.pk}/'
        url = detail_url + 'whatsapp/'
        self.assertTrue(Client().post(url).url.startswith('/staff/login/'))

        for changes in ({'customer_phone': 'invalid'}, {'status': 'cancelled', 'customer_phone': '+17585550101'}):
            with self.subTest(changes=changes):
                Order.objects.filter(pk=order.pk).update(**changes)
                self.assertNotContains(self.client.get(detail_url), 'Send order confirmation on WhatsApp')
                self.assertRedirects(self.client.post(url), detail_url)

        StoreSettings.objects.update(workflows_enabled=False)
        self.assertEqual(self.client.post(url).status_code, 403)

    def test_closed_enquiry_requires_reopening(self):
        for status in ['completed', 'cancelled']:
            self.enquiry.status = status
            self.enquiry.save()
            self.assertContains(self.client.post(f'/staff/enquiries/{self.enquiry.pk}/confirm/', self.confirmation()), 'Reopen')
        self.assertFalse(Order.objects.exists())

    def test_deposit_balance_and_statuses_are_independent(self):
        order = self.convert()
        url = f'/staff/orders/{order.pk}/payments/'
        data = self.payment(order)
        self.assertEqual(self.client.post(url, data).status_code, 302)
        order.refresh_from_db()
        self.assertEqual(order.paid_total, Decimal('100'))
        self.assertEqual(order.balance, Decimal('250'))
        self.assertEqual(order.payment_status, 'Part paid')
        self.assertEqual(order.status, 'confirmed')
        self.assertEqual(self.client.post(url, data).status_code, 302)
        self.assertEqual(order.payments.count(), 1)
        self.assertEqual(self.client.post(url, self.payment(order, amount='250', method='bank')).status_code, 302)
        order.refresh_from_db()
        self.assertEqual(order.payment_status, 'Paid')
        self.assertEqual(order.status, 'confirmed')
        self.assertEqual(order.balance, 0)
        self.assertEqual(order.payments.first().recorded_by, self.staff)

    def test_invalid_future_overpayment_and_stale_payments_rejected(self):
        order = self.convert()
        url = f'/staff/orders/{order.pk}/payments/'
        for changes in [{'amount': '0'}, {'amount': '-10'}, {'amount': '350.01'}, {'amount': '1.001'},
                        {'received_on': (timezone.localdate()+timedelta(days=1)).isoformat()}, {'method': 'fake'}, {'revision': 999}]:
            response = self.client.post(url, self.payment(order, **changes))
            self.assertEqual(response.status_code, 200)
            self.assertFalse(Payment.objects.exists())
        self.client.post(url, self.payment(order))
        self.client.post(url, self.payment(order, amount='250'))
        self.assertEqual(Payment.objects.count(), 1)

    def test_cancel_retains_money_and_records_reason_and_actor(self):
        order = self.convert()
        self.client.post(f'/staff/orders/{order.pk}/payments/', self.payment(order))
        order.refresh_from_db()
        url = f'/staff/orders/{order.pk}/status/'
        self.assertContains(self.client.post(url, {'revision': order.revision, 'status': 'cancelled'}), 'reason for cancellation')
        self.assertEqual(self.client.post(url, {'revision': order.revision, 'status': 'cancelled', 'reason': 'Customer requested cancellation.'}).status_code, 302)
        order.refresh_from_db()
        self.assertEqual(order.status, 'cancelled')
        self.assertEqual(order.payment_status, 'Part paid')
        self.assertEqual(order.paid_total, 100)
        self.assertIn('Customer requested cancellation', order.activity.first().body)
        self.assertEqual(order.activity.first().actor, self.staff)
        self.assertContains(self.client.get(f'/staff/orders/{order.pk}/'), 'refund review is required')
        self.client.post(f'/staff/orders/{order.pk}/payments/', self.payment(order))
        self.assertEqual(Payment.objects.count(), 1)
        self.client.post(url, {'revision': order.revision, 'status': 'confirmed'})
        order.refresh_from_db()
        self.assertEqual(order.status, 'cancelled')

    def test_completed_order_can_still_have_a_balance(self):
        order = self.convert()
        for status in ['preparing', 'ready', 'completed']:
            self.client.post(f'/staff/orders/{order.pk}/status/', {'revision': order.revision, 'status': status})
            order.refresh_from_db()
        self.assertEqual(order.status, 'completed')
        self.assertEqual(order.payment_status, 'Unpaid')
        self.client.post(f'/staff/orders/{order.pk}/payments/', self.payment(order, amount='350'))
        self.assertEqual(order.payment_status, 'Paid')

    def test_void_is_superuser_only_and_retains_original_and_reason(self):
        order = self.convert()
        self.client.post(f'/staff/orders/{order.pk}/payments/', self.payment(order))
        order.refresh_from_db()
        payment = order.payments.get()
        url = f'/staff/payments/{payment.pk}/void/'
        self.assertEqual(self.client.get(url).status_code, 403)
        self.assertEqual(self.client.post(url, {'reason': 'Duplicate receipt', 'revision': order.revision}).status_code, 403)
        self.client.force_login(self.owner)
        self.assertEqual(self.client.post(url, {'reason': '', 'revision': order.revision}).status_code, 200)
        self.assertEqual(self.client.post(url, {'reason': 'Duplicate receipt', 'revision': order.revision}).status_code, 302)
        payment.refresh_from_db()
        self.assertEqual(payment.amount, 100)
        self.assertEqual(payment.void.reason, 'Duplicate receipt')
        self.assertEqual(payment.void.approved_by, self.owner)
        self.assertEqual(order.paid_total, 0)
        self.assertEqual(order.balance, 350)
        self.assertContains(self.client.get(f'/staff/orders/{order.pk}/'), 'Voided recording')
        draft = self.client.post(f'/staff/orders/{order.pk}/whatsapp/').url
        self.assertIn('Payment received: EC$0.00', parse_qs(urlsplit(draft).query)['text'][0])
        order.refresh_from_db()
        self.client.post(url, {'reason': 'Again', 'revision': order.revision})
        self.assertEqual(PaymentVoid.objects.count(), 1)

    def test_order_search_status_payment_filters(self):
        order = self.convert()
        self.assertEqual(self.client.get('/staff/orders/', {'q': order.reference}).context['page'].paginator.count, 1)
        self.assertEqual(self.client.get('/staff/orders/', {'payment': 'owed'}).context['page'].paginator.count, 1)
        self.assertEqual(self.client.get('/staff/orders/', {'payment': 'paid'}).context['page'].paginator.count, 0)
        self.client.post(f'/staff/orders/{order.pk}/payments/', self.payment(order, amount='350'))
        self.assertEqual(self.client.get('/staff/orders/', {'payment': 'paid'}).context['page'].paginator.count, 1)
        self.assertEqual(self.client.get('/staff/orders/', {'payment': 'owed'}).context['page'].paginator.count, 0)

    def test_all_reads_and_mutations_require_active_staff_and_csrf(self):
        order = self.convert()
        urls = ['/staff/orders/', f'/staff/orders/{order.pk}/', f'/staff/orders/{order.pk}/payments/',
            f'/staff/orders/{order.pk}/status/', f'/staff/enquiries/{self.enquiry.pk}/confirm/']
        for user in [None, self.customer]:
            self.client.logout()
            if user:
                self.client.force_login(user)
            for url in urls:
                self.assertEqual(self.client.get(url).status_code, 302)
                self.assertEqual(self.client.post(url, {}).status_code, 302)
        self.client.force_login(self.staff)
        self.assertEqual(self.client.get(f'/staff/orders/{order.pk}/payments/').status_code, 405)
        self.assertEqual(self.client.get(f'/staff/orders/{order.pk}/status/').status_code, 405)
        client = Client(enforce_csrf_checks=True)
        client.force_login(self.staff)
        self.assertEqual(client.post(f'/staff/orders/{order.pk}/payments/', self.payment(order)).status_code, 403)
        response = client.get(f'/staff/orders/{order.pk}/')
        self.assertIn('no-store', response.headers['Cache-Control'])
        self.assertEqual(response.headers['X-Robots-Tag'], 'noindex, nofollow')

    def test_status_and_void_reject_stale_revision_and_notes_are_retained(self):
        order = self.convert()
        url = f'/staff/orders/{order.pk}/status/'
        self.client.post(url, {'revision': order.revision, 'status': 'confirmed', 'reason': '<script>Private preparation note</script>'})
        order.refresh_from_db()
        self.assertIn('Private preparation note', order.activity.first().body)
        response = self.client.get(f'/staff/orders/{order.pk}/')
        self.assertNotContains(response, '<script>Private preparation note</script>')
        self.assertContains(response, '&lt;script&gt;Private preparation note')
        self.client.post(url, {'revision': 1, 'status': 'ready'})
        order.refresh_from_db()
        self.assertEqual(order.status, 'confirmed')
        self.client.post(f'/staff/orders/{order.pk}/payments/', self.payment(order))
        payment = order.payments.get()
        self.client.force_login(self.owner)
        self.client.post(f'/staff/payments/{payment.pk}/void/', {'revision': 1, 'reason': 'Stale correction'})
        self.assertFalse(PaymentVoid.objects.exists())

    def test_voided_payment_does_not_match_paid_filter_and_key_cannot_cross_orders(self):
        order = self.convert()
        data = self.payment(order, amount='350')
        self.client.post(f'/staff/orders/{order.pk}/payments/', data)
        other_enquiry = StaffEnquiry.objects.create(customer_name='Other customer', customer_phone='+17585550102', product_name='Custom', quantity=1)
        self.client.post(f'/staff/enquiries/{other_enquiry.pk}/confirm/', {**self.confirmation(), 'revision': 1})
        other_order = Order.objects.get(enquiry=other_enquiry)
        self.client.post(f'/staff/orders/{other_order.pk}/payments/', data)
        self.assertFalse(other_order.payments.exists())
        self.client.force_login(self.owner)
        order.refresh_from_db()
        self.client.post(f'/staff/payments/{order.payments.get().pk}/void/', {'revision': order.revision, 'reason': 'Wrong order'})
        self.assertEqual(self.client.get('/staff/orders/', {'payment': 'paid'}).context['page'].paginator.count, 0)
        self.assertEqual(self.client.get('/staff/orders/', {'payment': 'owed'}).context['page'].paginator.count, 2)


class OrderSeedTests(TestCase):
    def test_seed_is_local_only_idempotent_and_covers_balances(self):
        from django.test import override_settings
        from django.core.management.base import CommandError
        with override_settings(DEBUG=False):
            with self.assertRaises(CommandError):
                call_command('seed_orders', stdout=StringIO())
        with override_settings(DEBUG=True):
            call_command('seed_orders', stdout=StringIO())
            self.assertEqual(Order.objects.count(), 3)
            self.assertEqual({order.payment_status for order in Order.objects.all()}, {'Paid', 'Part paid', 'Unpaid'})
            order = Order.objects.first()
            order.status = 'completed'
            order.save()
            call_command('seed_orders', stdout=StringIO())
            self.assertEqual(Order.objects.count(), 3)
            order.refresh_from_db()
            self.assertEqual(order.status, 'completed')
            self.assertEqual(Payment.objects.count(), 2)
