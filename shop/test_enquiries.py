from datetime import timedelta
from io import StringIO
from urllib.parse import parse_qs, urlsplit
from django.conf import settings
from django.core.management import call_command
from django.test import Client, TestCase, override_settings
from django.utils import timezone
from .forms import EnquiryForm
from .models import LocationDaily, Product, RequestDaily, UsageDaily

BROWSER = 'Mozilla/5.0 EnquiryPreviewTest'


class EnquiryTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        call_command('seed_products', stdout=StringIO())
        cls.product = Product.objects.get(code='FH-002')

    def data(self, **changes):
        return {'preferred_date': (timezone.localdate() + timedelta(days=7)).isoformat(), 'fulfilment': 'collection', 'card_message': 'Happy birthday! With love 🌷', **changes}

    def test_seeded_flower_links_to_local_enquiry_form(self):
        self.assertEqual(self.product.enquiry_url, '/flowers/FH-002/enquire/')
        response = self.client.get(self.product.enquiry_url)
        self.assertContains(response, 'Birthday Wishes')
        self.assertContains(response, 'EC$170.00')
        self.assertContains(response, 'Review your message')
        self.assertContains(response, 'name="preferred_date"')
        self.assertEqual(response.headers['X-Robots-Tag'], 'noindex, nofollow')
        self.assertIn('no-store', response.headers['Cache-Control'])

    @override_settings(DEBUG=True)
    def test_local_collection_and_delivery_examples_use_future_dates(self):
        for method in ['collection', 'delivery']:
            response = self.client.get(self.product.enquiry_url, {'demo': method})
            self.assertEqual(response.context['form'].initial['fulfilment'], method)
            self.assertGreater(response.context['form'].initial['preferred_date'], timezone.localdate())
            self.assertContains(response, 'Local testing')
        response = self.client.get(self.product.enquiry_url, {'demo': 'delivery'})
        self.assertEqual(response.context['form'].initial['delivery_area'], 'Castries')

    @override_settings(DEBUG=False)
    def test_production_has_no_demo_prefill_or_links(self):
        response = self.client.get(self.product.enquiry_url, {'demo': 'delivery'})
        self.assertNotContains(response, 'Local testing')
        self.assertEqual(response.context['form'].initial, {})

    def test_review_keeps_message_local_and_does_not_count_whatsapp_open(self):
        response = self.client.post(self.product.enquiry_url, self.data(), HTTP_USER_AGENT=BROWSER)
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Nothing has been sent or reserved.')
        self.assertContains(response, 'Happy birthday! With love 🌷')
        self.assertContains(response, 'Item: FH-002')
        self.assertContains(response, 'Listed price: EC$170.00')
        self.assertContains(response, 'Receiving flowers: Collection')
        self.assertNotIn('wa.me', response.content.decode())
        self.assertEqual(UsageDaily.objects.filter(event='whatsapp_product').count(), 0)
        self.assertEqual(Product.objects.count(), 4)

    def test_delivery_requires_an_area_and_past_dates_are_rejected(self):
        response = self.client.post(self.product.enquiry_url, self.data(fulfilment='delivery'))
        self.assertIn('delivery_area', response.context['form'].errors)
        response = self.client.post(self.product.enquiry_url, self.data(preferred_date=(timezone.localdate() - timedelta(days=1)).isoformat()))
        self.assertIn('preferred_date', response.context['form'].errors)
        self.assertNotContains(response, 'YOUR MESSAGE IS READY')
        self.assertFalse(EnquiryForm(self.data(card_message='x' * 501)).is_valid())
        self.assertFalse(EnquiryForm(self.data(fulfilment='invalid')).is_valid())

    def test_today_is_valid_and_collection_omits_stale_delivery_details(self):
        form = EnquiryForm(self.data(preferred_date=timezone.localdate().isoformat(), delivery_area='Old delivery address'))
        self.assertTrue(form.is_valid())
        message = form.message_for(self.product)
        self.assertNotIn('Old delivery address', message)
        self.assertNotIn('Delivery area:', message)

    def test_edit_preserves_entered_details(self):
        data = self.data(fulfilment='delivery', delivery_area='Castries', edit='1')
        response = self.client.post(self.product.enquiry_url, data)
        self.assertContains(response, 'Review your message')
        self.assertNotContains(response, 'YOUR MESSAGE IS READY')
        self.assertEqual(response.context['form']['delivery_area'].value(), 'Castries')
        self.assertEqual(response.context['form']['card_message'].value(), data['card_message'])

    def test_htmx_reviews_and_edits_only_replace_the_panel(self):
        response = self.client.post(self.product.enquiry_url, self.data(), HTTP_HX_REQUEST='true')
        self.assertContains(response, 'id="enquiry-panel"')
        self.assertContains(response, 'Open WhatsApp')
        self.assertNotContains(response, '<!doctype html>')
        self.assertIn('HX-Request', response.headers['Vary'])
        response = self.client.post(self.product.enquiry_url, self.data(edit='1'), HTTP_HX_REQUEST='true')
        self.assertContains(response, 'Review your message')
        self.assertNotContains(response, '<!doctype html>')

    def test_open_whatsapp_builds_exact_message_without_following_external_redirect(self):
        response = self.client.post('/flowers/FH-002/enquire/open/', self.data(fulfilment='delivery', delivery_area='Castries'), HTTP_USER_AGENT=BROWSER)
        self.assertEqual(response.status_code, 302)
        url = urlsplit(response.url)
        self.assertEqual((url.scheme, url.netloc, url.path), ('https', 'wa.me', '/17582845648'))
        message = parse_qs(url.query)['text'][0]
        for text in ['FH-002', 'Birthday Wishes', 'EC$170.00', 'Delivery area: Castries', 'Happy birthday! With love 🌷', 'Please confirm availability']:
            self.assertIn(text, message)
        self.assertEqual(UsageDaily.objects.get(event='whatsapp_product').count, 1)
        self.assertIn('no-store', response.headers['Cache-Control'])
        saved = str(list(UsageDaily.objects.values())) + str(list(RequestDaily.objects.values())) + str(list(LocationDaily.objects.values()))
        self.assertNotIn('Happy birthday!', saved)
        self.assertNotIn('Castries', saved)

    def test_unavailable_or_missing_flowers_cannot_be_enquired_about(self):
        Product.objects.filter(pk=self.product.pk).update(available=False)
        self.assertEqual(self.client.get(self.product.enquiry_url).status_code, 404)
        self.assertEqual(self.client.post('/flowers/FH-002/enquire/open/', self.data()).status_code, 404)
        self.assertEqual(self.client.get('/flowers/missing/enquire/').status_code, 404)
        self.assertEqual(UsageDaily.objects.filter(event='whatsapp_product').count(), 0)

    def test_final_step_revalidates_data_and_uses_current_price(self):
        response = self.client.post('/flowers/FH-002/enquire/open/', self.data(fulfilment='delivery'))
        self.assertEqual(response.status_code, 200)
        self.assertIn('delivery_area', response.context['form'].errors)
        Product.objects.filter(pk=self.product.pk).update(price='180.50')
        response = self.client.post('/flowers/FH-002/enquire/open/', self.data(price='0.01', product_code='FAKE'))
        message = parse_qs(urlsplit(response.url).query)['text'][0]
        self.assertIn('EC$180.50', message)
        self.assertIn('FH-002', message)
        self.assertNotIn('FAKE', message)
        self.assertNotIn('EC$0.01', message)
        self.assertEqual(self.client.get('/flowers/FH-002/enquire/open/').status_code, 405)

    def test_card_text_is_escaped_and_long_unicode_round_trips(self):
        malicious = '</pre><script>alert("no")</script>'
        response = self.client.post(self.product.enquiry_url, self.data(card_message=malicious))
        self.assertNotContains(response, malicious)
        self.assertContains(response, '&lt;/pre&gt;')
        message = '🌷' * 500
        response = self.client.post('/flowers/FH-002/enquire/open/', self.data(card_message=message))
        self.assertEqual(response.status_code, 302)
        self.assertIn(message, parse_qs(urlsplit(response.url).query)['text'][0])
        self.assertLess(len(response.url), 12 * 1024)

    def test_csrf_required_and_valid_token_works(self):
        client = Client(enforce_csrf_checks=True)
        self.assertEqual(client.post(self.product.enquiry_url, self.data()).status_code, 403)
        self.assertEqual(client.post('/flowers/FH-002/enquire/open/', self.data()).status_code, 403)
        client.get(self.product.enquiry_url)
        token = client.cookies['csrftoken'].value
        response = client.post(self.product.enquiry_url, self.data(csrfmiddlewaretoken=token))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'YOUR MESSAGE IS READY')
