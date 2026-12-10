from datetime import timedelta
from decimal import Decimal
from io import StringIO
from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import Client, TestCase, override_settings
from django.utils import timezone
from .models import EnquiryActivity, Product, RequestDaily, StaffEnquiry, UsageDaily


class StaffTrackingTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        call_command('seed_products', stdout=StringIO())
        User = get_user_model()
        cls.staff = User.objects.create_user('tracking-staff', is_staff=True)
        cls.other_staff = User.objects.create_user('tracking-other', is_staff=True)
        cls.customer = User.objects.create_user('tracking-customer')
        cls.product = Product.objects.get(code='FH-002')

    def setUp(self):
        self.client.force_login(self.staff)

    def data(self, **changes):
        return {'customer_name': 'Private customer example', 'customer_phone': '2845648', 'product': str(self.product.pk), 'quantity': '1', 'preferred_date': timezone.localdate().isoformat(), 'fulfilment': 'collection', 'delivery_area': '', 'card_message': 'Private card message', 'request_details': 'Birthday enquiry received by phone.', 'quoted_total': '170.00', 'status': 'new', 'revision': '1', **changes}

    def create_record(self, **changes):
        response = self.client.post('/staff/enquiries/new/', self.data(**changes))
        self.assertEqual(response.status_code, 302)
        return StaffEnquiry.objects.latest('pk')

    def test_active_staff_can_record_and_view_audited_enquiry(self):
        record = self.create_record()
        self.assertEqual(record.customer_phone, '+17582845648')
        self.assertEqual(record.product_code, 'FH-002')
        self.assertEqual(record.product_name, 'Birthday Wishes')
        self.assertEqual(record.created_by, self.staff)
        self.assertEqual(record.updated_by, self.staff)
        self.assertEqual(record.quoted_total, Decimal('170'))
        self.assertEqual(record.activity.get().kind, 'created')
        response = self.client.get(f'/staff/enquiries/{record.pk}/')
        self.assertContains(response, record.reference)
        self.assertContains(response, 'Private customer example')
        self.assertIn('no-store', response.headers['Cache-Control'])
        self.assertEqual(response.headers['X-Robots-Tag'], 'noindex, nofollow')

    def test_every_endpoint_requires_active_staff_for_reads_and_writes(self):
        record = self.create_record()
        urls = ['/staff/enquiries/', '/staff/enquiries/new/', f'/staff/enquiries/{record.pk}/', f'/staff/enquiries/{record.pk}/edit/', f'/staff/enquiries/{record.pk}/status/', f'/staff/enquiries/{record.pk}/notes/']
        for user in [None, self.customer]:
            self.client.logout()
            if user:
                self.client.force_login(user)
            for url in urls:
                self.assertEqual(self.client.get(url).status_code, 302)
                self.assertEqual(self.client.post(url, self.data()).status_code, 302)
                self.assertEqual(self.client.get(url, HTTP_HX_REQUEST='true').status_code, 302)
        self.staff.is_active = False
        self.staff.save()
        self.client.force_login(self.staff)
        self.assertEqual(self.client.get('/staff/enquiries/').status_code, 302)
        record.refresh_from_db()
        self.assertEqual(record.status, 'new')

    def test_status_workflow_and_reopening_are_logged_with_actor(self):
        record = self.create_record()
        for status in ['confirmed', 'ready', 'completed', 'new', 'cancelled']:
            response = self.client.post(f'/staff/enquiries/{record.pk}/status/', {'status': status, 'revision': record.revision})
            self.assertEqual(response.status_code, 302)
            record.refresh_from_db()
            self.assertEqual(record.status, status)
            latest = record.activity.first()
            self.assertEqual(latest.kind, 'status')
            self.assertEqual(latest.actor, self.staff)
            self.assertIn(record.get_status_display(), latest.body)
        self.assertFalse(record.is_open)
        self.assertFalse(record.is_overdue)

    def test_stale_status_and_invalid_status_cannot_overwrite_newer_work(self):
        record = self.create_record()
        self.client.post(f'/staff/enquiries/{record.pk}/status/', {'status': 'confirmed', 'revision': 1})
        response = self.client.post(f'/staff/enquiries/{record.pk}/status/', {'status': 'completed', 'revision': 1}, follow=True)
        self.assertContains(response, 'The status was not changed.')
        self.client.post(f'/staff/enquiries/{record.pk}/status/', {'status': 'not-real', 'revision': 2})
        record.refresh_from_db()
        self.assertEqual(record.status, 'confirmed')
        self.assertEqual(record.activity.filter(kind='status').count(), 1)

    def test_edit_records_field_changes_status_and_current_actor(self):
        record = self.create_record()
        self.client.force_login(self.other_staff)
        response = self.client.post(f'/staff/enquiries/{record.pk}/edit/', self.data(customer_name='Updated customer', status='ready', quoted_total='180.50'))
        self.assertEqual(response.status_code, 302)
        record.refresh_from_db()
        self.assertEqual(record.customer_name, 'Updated customer')
        self.assertEqual(record.status, 'ready')
        self.assertEqual(record.quoted_total, Decimal('180.50'))
        self.assertEqual(record.updated_by, self.other_staff)
        self.assertEqual(record.created_by, self.staff)
        self.assertEqual(record.revision, 2)
        self.assertIn('New → Ready', record.activity.first().body)

    def test_stale_edit_preserves_the_latest_saved_fields(self):
        record = self.create_record()
        self.client.post(f'/staff/enquiries/{record.pk}/edit/', self.data(customer_name='Latest saved name'))
        response = self.client.post(f'/staff/enquiries/{record.pk}/edit/', self.data(customer_name='Stale overwrite', status='completed'))
        self.assertContains(response, 'Another staff member changed this enquiry.')
        record.refresh_from_db()
        self.assertEqual(record.customer_name, 'Latest saved name')
        self.assertEqual(record.status, 'new')

    def test_staff_notes_append_and_escape_html(self):
        record = self.create_record()
        note = '<script>alert("private")</script> Customer called back.'
        response = self.client.post(f'/staff/enquiries/{record.pk}/notes/', {'body': note}, follow=True)
        self.assertContains(response, 'Staff note added.')
        self.assertNotContains(response, '<script>alert("private")</script>')
        self.assertContains(response, '&lt;script&gt;')
        record.refresh_from_db()
        self.assertEqual(record.revision, 2)
        self.assertEqual(record.activity.first().body, note)
        self.assertEqual(record.activity.first().actor, self.staff)
        response = self.client.post(f'/staff/enquiries/{record.pk}/notes/', {'body': '  '})
        self.assertEqual(response.status_code, 200)
        self.assertIn('body', response.context['note_form'].errors)
        self.assertEqual(record.activity.filter(kind='note').count(), 1)

    def test_product_deletion_preserves_historical_item_and_notes(self):
        record = self.create_record()
        self.product.delete()
        record.refresh_from_db()
        self.assertIsNone(record.product_id)
        self.assertEqual((record.product_code, record.product_name), ('FH-002', 'Birthday Wishes'))
        response = self.client.get(f'/staff/enquiries/{record.pk}/')
        self.assertContains(response, 'Birthday Wishes')
        data = self.data(product='', request_details='', status='confirmed')
        response = self.client.post(f'/staff/enquiries/{record.pk}/edit/', data)
        self.assertEqual(response.status_code, 302)
        record.refresh_from_db()
        self.assertEqual(record.product_name, 'Birthday Wishes')
        self.assertEqual(record.status, 'confirmed')

    def test_switching_to_custom_arrangement_updates_snapshot(self):
        record = self.create_record()
        response = self.client.post(f'/staff/enquiries/{record.pk}/edit/', self.data(product='', request_details='Custom yellow bouquet'))
        self.assertEqual(response.status_code, 302)
        record.refresh_from_db()
        self.assertEqual(record.product_name, 'Custom arrangement')
        self.assertEqual(record.product_code, '')
        self.assertIsNone(record.product)

    def test_validation_and_backfilled_dates(self):
        for changes, field in [({'quantity': '0'}, 'quantity'), ({'quantity': '100'}, 'quantity'), ({'quoted_total': '-1'}, 'quoted_total'), ({'customer_phone': 'javascript:alert(1)'}, 'customer_phone'), ({'fulfilment': 'delivery'}, 'delivery_area'), ({'product': '', 'request_details': ''}, 'request_details')]:
            response = self.client.post('/staff/enquiries/new/', self.data(**changes))
            self.assertEqual(response.status_code, 200)
            self.assertIn(field, response.context['form'].errors)
        self.assertEqual(StaffEnquiry.objects.count(), 0)
        record = self.create_record(preferred_date=(timezone.localdate() - timedelta(days=3)).isoformat(), status='completed', customer_phone='')
        self.assertEqual(record.status, 'completed')
        self.assertFalse(record.customer_whatsapp_url)

    def test_search_filters_counts_and_htmx_pagination(self):
        today = timezone.localdate()
        a = self.create_record(customer_name='Birthday pickup', preferred_date=today.isoformat())
        self.create_record(customer_name='Overdue enquiry', preferred_date=(today - timedelta(days=1)).isoformat())
        self.create_record(customer_name='Completed past enquiry', preferred_date=(today - timedelta(days=1)).isoformat(), status='completed')
        response = self.client.get('/staff/enquiries/')
        self.assertEqual(response.context['open_count'], 2)
        self.assertEqual(response.context['today_count'], 1)
        self.assertEqual(response.context['overdue_count'], 1)
        self.assertEqual(response.context['completed_count'], 1)
        response = self.client.get('/staff/enquiries/', {'q': a.reference}, HTTP_HX_REQUEST='true')
        self.assertContains(response, 'Birthday pickup')
        self.assertNotContains(response, 'Overdue enquiry')
        self.assertNotContains(response, '<!doctype html>')
        self.assertIn('no-store', response.headers['Cache-Control'])
        self.assertEqual(self.client.get('/staff/enquiries/', {'status': 'all', 'due': 'overdue'}).context['page'].paginator.count, 1)
        self.assertEqual(self.client.get('/staff/enquiries/', {'status': 'completed'}).context['page'].paginator.count, 1)
        self.assertEqual(self.client.get('/staff/enquiries/', {'status': 'garbage', 'page': 'invalid', 'q': '9' * 120}).status_code, 200)

    def test_mutations_require_post_and_csrf(self):
        record = self.create_record()
        for action in ['status', 'notes']:
            self.assertEqual(self.client.get(f'/staff/enquiries/{record.pk}/{action}/').status_code, 405)
        client = Client(enforce_csrf_checks=True)
        client.force_login(self.staff)
        self.assertEqual(client.post('/staff/enquiries/new/', self.data()).status_code, 403)
        self.assertEqual(client.post(f'/staff/enquiries/{record.pk}/status/', {'status': 'ready', 'revision': 1}).status_code, 403)
        self.assertEqual(client.post(f'/staff/enquiries/{record.pk}/notes/', {'body': 'Not accepted'}).status_code, 403)

    def test_customer_details_stay_private_and_do_not_enter_analytics(self):
        record = self.create_record()
        self.client.logout()
        response = self.client.get('/')
        self.assertNotContains(response, record.customer_name)
        self.assertNotContains(self.client.get('/sitemap.xml'), '/staff/enquiries/')
        saved = str(list(UsageDaily.objects.values())) + str(list(RequestDaily.objects.values()))
        self.assertNotIn(record.customer_name, saved)
        self.assertNotIn(record.card_message, saved)
        self.assertNotIn(record.customer_phone, saved)

    def test_public_enquiry_drafts_do_not_create_staff_records(self):
        self.client.logout()
        data = {'preferred_date': timezone.localdate().isoformat(), 'fulfilment': 'collection', 'card_message': 'A public draft'}
        self.client.post('/flowers/FH-002/enquire/', data)
        self.client.post('/flowers/FH-002/enquire/open/', data)
        self.assertEqual(StaffEnquiry.objects.count(), 0)

    def test_customer_chat_is_a_draft_with_a_normalized_number(self):
        from urllib.parse import parse_qs, urlsplit
        record = self.create_record()
        url = urlsplit(record.customer_whatsapp_url)
        self.assertEqual(url.netloc, 'wa.me')
        self.assertEqual(url.path, '/17582845648')
        self.assertIn(record.reference, parse_qs(url.query)['text'][0])
        record.customer_phone = 'malicious.example'
        self.assertEqual(record.customer_whatsapp_url, '')


class DemoEnquirySeedTests(TestCase):
    @override_settings(DEBUG=True)
    def test_local_seed_covers_stages_and_preserves_staff_edits(self):
        call_command('seed_staff_enquiries', stdout=StringIO())
        self.assertEqual(StaffEnquiry.objects.count(), 6)
        self.assertEqual(set(StaffEnquiry.objects.values_list('status', flat=True)), set(StaffEnquiry.Status.values))
        self.assertTrue(all(row.customer_name.startswith('Demo customer') and not row.customer_phone for row in StaffEnquiry.objects.all()))
        record = StaffEnquiry.objects.get(demo_key='staff-demo-birthday')
        record.status = 'ready'
        record.save()
        call_command('seed_staff_enquiries', stdout=StringIO())
        self.assertEqual(StaffEnquiry.objects.count(), 6)
        record.refresh_from_db()
        self.assertEqual(record.status, 'ready')
        self.assertEqual(EnquiryActivity.objects.count(), 6)

    @override_settings(DEBUG=False)
    def test_demo_seed_refuses_production(self):
        with self.assertRaises(CommandError):
            call_command('seed_staff_enquiries', stdout=StringIO())
        self.assertEqual(StaffEnquiry.objects.count(), 0)
