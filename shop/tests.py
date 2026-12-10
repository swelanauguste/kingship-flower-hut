from decimal import Decimal
from io import StringIO
from urllib.parse import parse_qs, urlparse
from django.core.management import call_command
from django.test import TestCase, override_settings
from django.urls import reverse
from .models import Product

class StorefrontTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        call_command('seed_products', stdout=StringIO())

    def test_home_renders_confirmed_prices_and_item_codes(self):
        response = self.client.get('/')
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'EC$425')
        self.assertContains(response, 'FH-001')
        self.assertContains(response, 'Sunset in Bloom')

    def test_occasion_filter_and_search_compose(self):
        response = self.client.get('/', {'occasion': 'birthday', 'q': 'FH-002'})
        self.assertEqual(list(response.context['products'].values_list('code', flat=True)), ['FH-002'])
        response = self.client.get('/', {'occasion': 'birthday', 'q': 'FH-001'})
        self.assertContains(response, 'No blooms found just yet.')

    def test_htmx_response_only_contains_catalogue_and_varies_cache(self):
        response = self.client.get('/', {'q': 'FH-003'}, HTTP_HX_REQUEST='true')
        self.assertContains(response, 'Roses &amp; Sweet Moments')
        self.assertNotContains(response, '<!doctype html>')
        self.assertIn('HX-Request', response.headers['Vary'])

    def test_price_sorting_and_invalid_sort(self):
        response = self.client.get('/', {'sort': 'price-high'})
        self.assertEqual(response.context['products'][0].code, 'FH-003')
        self.assertEqual(self.client.get('/', {'sort': 'not-an-order'}).status_code, 200)

    @override_settings(WHATSAPP_NUMBER='17582845648')
    def test_whatsapp_uses_confirmed_number_and_encoded_item(self):
        product = Product.objects.get(code='FH-003')
        url = urlparse(product.whatsapp_url)
        self.assertEqual(url.netloc, 'wa.me')
        self.assertEqual(url.path, '/17582845648')
        message = parse_qs(url.query)['text'][0]
        for expected in ['FH-003', 'Roses & Sweet Moments', 'EC$425.00']:
            self.assertIn(expected, message)

    def test_product_detail_and_missing_product(self):
        response = self.client.get(reverse('shop:product', args=['FH-001']))
        self.assertContains(response, 'Your message will include item FH-001')
        self.assertEqual(self.client.get('/flowers/missing/').status_code, 404)

    def test_unavailable_product_has_no_direct_order_link(self):
        product = Product.objects.get(code='FH-004')
        product.available = False
        product.save()
        response = self.client.get('/flowers/FH-004/')
        self.assertContains(response, 'currently unavailable')
        self.assertNotContains(response, product.whatsapp_url)
        self.assertIsNone(self.client.get('/').context['hero'])

    def test_seed_preserves_owner_edits(self):
        Product.objects.filter(code='FH-001').update(price=Decimal('199'))
        call_command('seed_products', stdout=StringIO())
        self.assertEqual(Product.objects.count(), 4)
        self.assertEqual(Product.objects.get(code='FH-001').price, Decimal('199'))

    def test_empty_catalogue_works(self):
        Product.objects.all().delete()
        self.assertContains(self.client.get('/'), 'No blooms found just yet.')

    def test_admin_requires_authentication(self):
        self.assertRedirects(self.client.get('/admin/'), '/admin/login/?next=/admin/')


class StaffCatalogueTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        from django.contrib.auth import get_user_model
        User = get_user_model()
        cls.staff = User.objects.create_user('florist', password='test-flower-password', is_staff=True)
        cls.customer = User.objects.create_user('customer', password='test-customer-password')
        call_command('seed_products', stdout=StringIO())

    def flower_data(self, **changes):
        data = {'name': 'Fresh Bouquet', 'description': 'A lovely new bouquet.', 'price': '195.50', 'occasion': 'everyday', 'available': 'on', 'display_order': '0'}
        return {**data, **changes}

    def test_all_management_routes_require_active_staff(self):
        flower = Product.objects.first()
        urls = ['/staff/', '/staff/flowers/new/', f'/staff/flowers/{flower.pk}/edit/', f'/staff/flowers/{flower.pk}/delete/']
        for user in [None, self.customer]:
            if user:
                self.client.force_login(user)
            for url in urls:
                self.assertEqual(self.client.get(url).status_code, 302)
                self.assertEqual(self.client.post(url, self.flower_data()).status_code, 302)
        self.assertEqual(Product.objects.count(), 4)
        self.staff.is_active = False
        self.staff.save()
        self.client.force_login(self.staff)
        self.assertEqual(self.client.get('/staff/').status_code, 302)

    def test_login_rejects_customer_and_accepts_staff(self):
        response = self.client.post('/staff/login/', {'username': 'customer', 'password': 'test-customer-password'})
        self.assertContains(response, 'This area is for Flower Hunt staff.')
        self.assertNotIn('_auth_user_id', self.client.session)
        response = self.client.post('/staff/login/', {'username': 'florist', 'password': 'test-flower-password'})
        self.assertRedirects(response, '/staff/')

    def test_login_does_not_redirect_to_external_next(self):
        response = self.client.post('/staff/login/?next=https://example.com', {'username': 'florist', 'password': 'test-flower-password', 'next': 'https://example.com'})
        self.assertRedirects(response, '/staff/')

    def test_staff_can_create_and_generated_code_is_not_user_controlled(self):
        self.client.force_login(self.staff)
        response = self.client.post('/staff/flowers/new/', self.flower_data(code='FAKE'))
        self.assertRedirects(response, '/staff/')
        flower = Product.objects.get(name='Fresh Bouquet')
        self.assertEqual(flower.code, 'FH-005')
        self.assertEqual(flower.price, Decimal('195.50'))
        self.assertContains(self.client.get(f'/flowers/{flower.code}/'), 'EC$195.50')

    def test_staff_can_edit_but_code_is_stable(self):
        self.client.force_login(self.staff)
        flower = Product.objects.get(code='FH-001')
        response = self.client.post(f'/staff/flowers/{flower.pk}/edit/', self.flower_data(name='Updated bouquet', code='FAKE', price='250'))
        self.assertRedirects(response, '/staff/')
        flower.refresh_from_db()
        self.assertEqual(flower.code, 'FH-001')
        self.assertEqual(flower.name, 'Updated bouquet')
        self.assertEqual(flower.price, Decimal('250'))
        self.assertContains(self.client.get('/flowers/FH-001/'), 'Updated bouquet')

    def test_get_delete_only_confirms_post_deletes_and_never_reuses_code(self):
        self.client.force_login(self.staff)
        flower = Product.objects.get(code='FH-004')
        url = f'/staff/flowers/{flower.pk}/delete/'
        self.assertContains(self.client.get(url), 'Delete this flower?')
        self.assertTrue(Product.objects.filter(pk=flower.pk).exists())
        self.assertRedirects(self.client.post(url), '/staff/')
        self.assertFalse(Product.objects.filter(pk=flower.pk).exists())
        self.client.post('/staff/flowers/new/', self.flower_data())
        new = Product.objects.get(name='Fresh Bouquet')
        self.assertEqual(new.code, 'FH-005')
        new.delete()
        self.client.post('/staff/flowers/new/', self.flower_data())
        self.assertEqual(Product.objects.get(name='Fresh Bouquet').code, 'FH-006')

    def test_invalid_price_and_invalid_image_do_not_create(self):
        from django.core.files.uploadedfile import SimpleUploadedFile
        self.client.force_login(self.staff)
        response = self.client.post('/staff/flowers/new/', self.flower_data(price='-1'))
        self.assertEqual(response.status_code, 200)
        self.assertIn('price', response.context['form'].errors)
        response = self.client.post('/staff/flowers/new/', self.flower_data(image=SimpleUploadedFile('fake.png', b'not an image', content_type='image/png')))
        self.assertIn('image', response.context['form'].errors)
        self.assertEqual(Product.objects.count(), 4)

    def test_upload_photo_and_toggle_availability(self):
        from io import BytesIO
        from tempfile import TemporaryDirectory
        from PIL import Image
        from django.core.files.uploadedfile import SimpleUploadedFile
        buffer = BytesIO()
        Image.new('RGB', (4, 4), 'pink').save(buffer, format='PNG')
        self.client.force_login(self.staff)
        with TemporaryDirectory() as media, override_settings(MEDIA_ROOT=media):
            photo = SimpleUploadedFile('bouquet.png', buffer.getvalue(), content_type='image/png')
            response = self.client.post('/staff/flowers/new/', self.flower_data(image=photo))
            self.assertRedirects(response, '/staff/')
            flower = Product.objects.get(name='Fresh Bouquet')
            self.assertTrue(flower.image.storage.exists(flower.image.name))
            data = self.flower_data()
            data.pop('available')
            response = self.client.post(f'/staff/flowers/{flower.pk}/edit/', data)
            self.assertRedirects(response, '/staff/')
            flower.refresh_from_db()
            self.assertFalse(flower.available)
            self.assertContains(self.client.get(f'/flowers/{flower.code}/'), 'currently unavailable')

    def test_staff_pages_and_htmx_search_render(self):
        self.client.force_login(self.staff)
        for url in ['/staff/', '/staff/flowers/new/', '/staff/flowers/1/edit/']:
            self.assertEqual(self.client.get(url).status_code, 200)
        response = self.client.get('/staff/', {'q': 'FH-002'}, HTTP_HX_REQUEST='true')
        self.assertContains(response, 'Birthday Wishes')
        self.assertNotContains(response, 'A Little Sunshine')
        self.assertNotContains(response, '<!doctype html>')
        self.assertIn('no-store', response.headers['Cache-Control'])

    def test_csrf_is_required_for_mutations(self):
        from django.test import Client
        client = Client(enforce_csrf_checks=True)
        client.force_login(self.staff)
        self.assertEqual(client.post('/staff/flowers/new/', self.flower_data()).status_code, 403)
        flower = Product.objects.first()
        self.assertEqual(client.post(f'/staff/flowers/{flower.pk}/delete/').status_code, 403)
        self.assertEqual(Product.objects.count(), 4)

    def test_logout_requires_post(self):
        self.client.force_login(self.staff)
        self.assertEqual(self.client.get('/staff/logout/').status_code, 405)
        self.assertRedirects(self.client.post('/staff/logout/'), '/staff/login/')
        self.assertNotIn('_auth_user_id', self.client.session)

    def test_sequential_codes_work_from_admin_model_path_too(self):
        first = Product.objects.create(name='First', description='Flowers', price=10, occasion='everyday')
        second = Product.objects.create(name='Second', description='Flowers', price=10, occasion='everyday')
        self.assertEqual(first.code, 'FH-005')
        self.assertEqual(second.code, 'FH-006')
        second.name = 'Renamed'
        second.save()
        self.assertEqual(second.code, 'FH-006')
