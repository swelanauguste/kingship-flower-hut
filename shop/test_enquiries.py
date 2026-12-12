from datetime import timedelta
from io import StringIO
from django.core.management import call_command
from django.test import Client, TestCase, override_settings
from django.utils import timezone
from .models import StaffEnquiry, UsageDaily, RequestDaily, StoreSettings


class WebsiteEnquiryTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        StoreSettings.objects.create(workflows_enabled=True)
        call_command('seed_products', stdout=StringIO())

    def data(self, **changes):
        response = self.client.get('/flowers/FH-002/enquire/')
        return {'customer_name': 'Private test customer', 'customer_phone': '2845648', 'quantity': 1,
            'preferred_date': (timezone.localdate()+timedelta(days=7)).isoformat(), 'fulfilment': 'collection',
            'card_message': 'Happy birthday 🌷', 'submission_key': response.context['form'].initial['submission_key'], **changes}

    def test_review_edit_and_submit_privately_with_no_whatsapp(self):
        data = self.data()
        response = self.client.post('/flowers/FH-002/enquire/', data, HTTP_HX_REQUEST='true')
        self.assertContains(response, 'Submit enquiry')
        self.assertContains(response, 'Happy birthday 🌷')
        self.assertNotContains(response, '<!doctype html>')
        self.assertNotContains(response, 'wa.me')
        self.assertFalse(StaffEnquiry.objects.exists())
        response = self.client.post('/flowers/FH-002/enquire/', {**data, 'edit': '1'})
        self.assertContains(response, 'Review enquiry')
        self.assertEqual(response.context['form']['customer_name'].value(), data['customer_name'])
        response = self.client.post('/flowers/FH-002/enquire/submit/', data, HTTP_USER_AGENT='Mozilla/5.0')
        self.assertRedirects(response, '/enquire/received/')
        record = StaffEnquiry.objects.get()
        self.assertEqual(record.customer_phone, '+17582845648')
        self.assertEqual(record.product_code, 'FH-002')
        self.assertEqual(record.source, 'website')
        self.assertIsNone(record.quoted_total)
        self.assertEqual(record.status, 'new')
        self.assertIsNone(record.created_by)
        self.assertEqual(record.activity.get().kind, 'created')
        self.assertEqual(UsageDaily.objects.get(event='enquiry_submitted').count, 1)
        receipt = self.client.get('/enquire/received/')
        self.assertContains(receipt, record.reference)
        self.assertNotContains(receipt, data['customer_name'])
        self.assertIn('no-store', receipt.headers['Cache-Control'])
        analytics = str(list(UsageDaily.objects.values())) + str(list(RequestDaily.objects.values()))
        self.assertNotIn(data['customer_name'], analytics)
        self.assertNotIn(data['card_message'], analytics)
        self.assertNotIn(record.customer_phone, analytics)

    def test_submission_is_idempotent_and_cannot_be_replayed_from_other_session(self):
        data = self.data()
        for _ in range(2):
            self.assertEqual(self.client.post('/flowers/FH-002/enquire/submit/', data).status_code, 302)
        self.assertEqual(StaffEnquiry.objects.count(), 1)
        self.assertEqual(Client().post('/flowers/FH-002/enquire/submit/', data).status_code, 400)
        self.assertEqual(Client().get('/enquire/received/').status_code, 302)

    def test_validation_availability_csrf_and_spam_trap(self):
        for change, field in [({'customer_phone': 'javascript:alert(1)'}, 'customer_phone'), ({'customer_name': ''}, 'customer_name'),
            ({'quantity': 0}, 'quantity'), ({'fulfilment': 'delivery'}, 'delivery_area'), ({'website': 'spam'}, 'website'),
            ({'preferred_date': (timezone.localdate()-timedelta(days=1)).isoformat()}, 'preferred_date'), ({'card_message': 'x'*501}, 'card_message')]:
            response = self.client.post('/flowers/FH-002/enquire/submit/', self.data(**change))
            self.assertIn(field, response.context['form'].errors)
        self.assertFalse(StaffEnquiry.objects.exists())
        client = Client(enforce_csrf_checks=True)
        self.assertEqual(client.post('/flowers/FH-002/enquire/submit/', self.data()).status_code, 403)
        from .models import Product
        data = self.data()
        Product.objects.filter(code='FH-002').update(available=False)
        self.assertEqual(self.client.post('/flowers/FH-002/enquire/submit/', data).status_code, 404)

    def test_html_escaped_delivery_and_general_custom_request(self):
        data = self.data(fulfilment='delivery', delivery_area='Castries', card_message='<script>bad()</script>')
        response = self.client.post('/flowers/FH-002/enquire/', data)
        self.assertNotContains(response, '<script>bad()</script>')
        self.assertContains(response, '&lt;script&gt;')
        self.assertEqual(self.client.post('/enquire/submit/', data).status_code, 200)
        self.assertFalse(StaffEnquiry.objects.exists())
        data['request_details'] = 'A custom yellow bouquet'
        self.assertEqual(self.client.post('/enquire/submit/', data).status_code, 302)
        record = StaffEnquiry.objects.get()
        self.assertEqual(record.product_name, 'Custom arrangement')
        self.assertEqual(record.delivery_area, 'Castries')

    @override_settings(DEBUG=False)
    def test_no_demo_on_production_and_public_call_options(self):
        response = self.client.get('/flowers/FH-002/enquire/?demo=delivery')
        self.assertNotContains(response, 'Local testing')
        self.assertNotIn('customer_name', response.context['form'].initial)
        self.assertContains(self.client.get('/'), 'Call Flower Hut')
        self.assertContains(self.client.get('/flowers/FH-002/'), 'tel:+17582845648')
        self.assertContains(self.client.get('/'), 'href="/go/whatsapp/"')

    @override_settings(DEBUG=True)
    def test_local_demo_and_session_submission_limit(self):
        response = self.client.get('/flowers/FH-002/enquire/?demo=delivery')
        self.assertEqual(response.context['form'].initial['delivery_area'], 'Castries')
        for _ in range(5):
            self.assertEqual(self.client.post('/flowers/FH-002/enquire/submit/', self.data()).status_code, 302)
        self.assertContains(self.client.post('/flowers/FH-002/enquire/submit/', self.data()), 'several enquiries recently')
        self.assertEqual(StaffEnquiry.objects.count(), 5)

    def test_valid_csrf_submission_and_long_unicode_keeps_text_in_staff_record(self):
        client = Client(enforce_csrf_checks=True)
        response = client.get('/flowers/FH-002/enquire/')
        data = {'customer_name': 'Fictional CSRF test', 'customer_phone': '2845648', 'quantity': 1,
            'preferred_date': timezone.localdate().isoformat(), 'fulfilment': 'collection', 'card_message': '🌷'*500,
            'submission_key': response.context['form'].initial['submission_key'], 'csrfmiddlewaretoken': client.cookies['csrftoken'].value}
        self.assertEqual(client.post('/flowers/FH-002/enquire/submit/', data).status_code, 302)
        self.assertEqual(StaffEnquiry.objects.get().card_message, '🌷'*500)
