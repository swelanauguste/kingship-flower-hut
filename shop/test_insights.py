import json
import re
from datetime import timedelta
from io import StringIO
from unittest.mock import MagicMock, patch
from urllib.error import URLError
from urllib.parse import parse_qs, urlsplit
from django.contrib.auth import get_user_model
from django.contrib.auth.models import AnonymousUser
from django.core.management import call_command
from django.db import OperationalError
from django.http import HttpResponse
from django.test import RequestFactory, TestCase, override_settings
from django.utils import timezone
from .analytics import InsightsMiddleware
from .models import MonitorCheck, Product, RequestDaily, UsageDaily
from .monitoring import probe_store, prune_insights

BROWSER = 'Mozilla/5.0 (iPhone; CPU iPhone OS 18_0 like Mac OS X) Mobile/15E148 Safari/604.1'


class SEOTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        call_command('seed_products', stdout=StringIO())

    def schema(self, response):
        match = re.search(r'<script type="application/ld\+json">(.*?)</script>', response.content.decode(), re.S)
        self.assertIsNotNone(match)
        return json.loads(match.group(1))

    def test_home_has_canonical_social_metadata_and_lowercase_credit(self):
        response = self.client.get('/')
        self.assertContains(response, '<link rel="canonical" href="https://flower-hut.kingship.info/">')
        self.assertContains(response, 'property="og:title"')
        self.assertContains(response, 'name="twitter:card"')
        self.assertContains(response, 'href="https://kingship.info"')
        self.assertContains(response, 'Built by <strong>kingship</strong>')
        graph = self.schema(response)['@graph']
        self.assertEqual(graph[1]['creator']['name'], 'kingship')

    def test_product_has_unique_metadata_xcd_price_and_availability(self):
        response = self.client.get('/flowers/FH-003/')
        self.assertContains(response, '<title>Roses &amp; Sweet Moments | Flower Hut Saint Lucia</title>')
        product = self.schema(response)['@graph'][0]
        self.assertEqual(product['sku'], 'FH-003')
        self.assertEqual(product['offers']['priceCurrency'], 'XCD')
        self.assertEqual(product['offers']['price'], '425.00')
        Product.objects.filter(code='FH-003').update(available=False)
        product = self.schema(self.client.get('/flowers/FH-003/'))['@graph'][0]
        self.assertEqual(product['offers']['availability'], 'https://schema.org/OutOfStock')

    def test_schema_cannot_break_out_of_script(self):
        malicious = '</script><script>alert("x")</script>'
        Product.objects.filter(code='FH-001').update(name=malicious, description=malicious)
        response = self.client.get('/flowers/FH-001/')
        self.assertNotContains(response, malicious)
        self.assertEqual(self.schema(response)['@graph'][0]['name'], malicious)

    def test_sitemap_and_robots_only_advertise_public_canonical_pages(self):
        import xml.etree.ElementTree as ET
        response = self.client.get('/sitemap.xml')
        self.assertEqual(response.status_code, 200)
        urls = [node.text for node in ET.fromstring(response.content).iter('{http://www.sitemaps.org/schemas/sitemap/0.9}loc')]
        self.assertEqual(len(urls), 6)
        self.assertIn('https://flower-hut.kingship.info/flowers/FH-004/', urls)
        self.assertFalse(any('/staff/' in url or '/go/' in url for url in urls))
        self.assertContains(self.client.get('/robots.txt'), 'Disallow: /staff/')
        self.assertContains(self.client.get('/robots.txt'), 'Sitemap: https://flower-hut.kingship.info/sitemap.xml')

    def test_filtered_pages_private_pages_and_errors_are_not_indexed(self):
        response = self.client.get('/', {'q': 'roses'})
        self.assertContains(response, 'content="noindex, follow"')
        response = self.client.get('/staff/login/')
        self.assertContains(response, 'content="noindex, nofollow"')
        self.assertEqual(response.headers['X-Robots-Tag'], 'noindex, nofollow')
        self.assertEqual(self.client.get('/missing/').headers['X-Robots-Tag'], 'noindex, nofollow')


@override_settings(INSIGHTS_ENABLED=True)
class UsageAndAccessTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        call_command('seed_products', stdout=StringIO())
        User = get_user_model()
        cls.staff = User.objects.create_user('staff', is_staff=True)
        cls.owner = User.objects.create_superuser('owner', password=None)
        cls.customer = User.objects.create_user('visitor')

    def test_page_views_are_aggregated_without_tracking_cookies(self):
        for _ in range(2):
            response = self.client.get('/flowers/FH-001/', HTTP_USER_AGENT=BROWSER)
        row = UsageDaily.objects.get()
        self.assertEqual((row.event, row.product_code, row.device, row.count), ('product_view', 'FH-001', 'Mobile', 2))
        self.assertFalse(response.cookies)

    @override_settings(WHATSAPP_NUMBER='17582845648', SITE_URL='https://flowers.example')
    def test_product_whatsapp_link_prefills_item_details_without_counting_a_submission(self):
        response = self.client.get('/go/whatsapp/FH-002/', HTTP_USER_AGENT=BROWSER)
        destination = urlsplit(response.url)
        self.assertEqual((destination.scheme, destination.netloc, destination.path), ('https', 'wa.me', '/17582845648'))
        product = Product.objects.get(code='FH-002')
        message = parse_qs(destination.query)['text'][0]
        self.assertTrue(message.startswith('[Flower Hut website enquiry]\n'))
        self.assertIn(f'item {product.code} — {product.name} (EC${product.price:.2f})', message)
        self.assertEqual(message.splitlines()[-1], 'https://flowers.example/flowers/FH-002/')
        self.assertEqual(response.headers['Cache-Control'], 'no-store')
        row = UsageDaily.objects.get()
        self.assertEqual((row.event, row.product_code, row.count), ('whatsapp_product', 'FH-002', 1))
        Product.objects.filter(code='FH-002').update(available=False)
        self.assertEqual(self.client.get('/go/whatsapp/FH-002/', HTTP_USER_AGENT=BROWSER).status_code, 404)
        row.refresh_from_db()
        self.assertEqual(row.count, 1)

    @override_settings(WHATSAPP_NUMBER='17582845648')
    def test_general_whatsapp_enquiry_has_no_open_redirect(self):
        response = self.client.get('/go/whatsapp/?next=https://example.com', HTTP_USER_AGENT=BROWSER)
        destination = urlsplit(response.url)
        self.assertEqual((destination.scheme, destination.netloc, destination.path), ('https', 'wa.me', '/17582845648'))
        message = parse_qs(destination.query)['text'][0]
        self.assertTrue(message.startswith('[Flower Hut website enquiry]\n'))
        self.assertIn('help choosing flowers', message)
        row = UsageDaily.objects.get()
        self.assertEqual((row.event, row.product_code, row.count), ('whatsapp_general', '', 1))

    def test_whatsapp_head_and_prefetch_requests_do_not_count_as_clicks(self):
        for path in ('/go/whatsapp/', '/go/whatsapp/FH-002/'):
            self.assertEqual(self.client.head(path, HTTP_USER_AGENT=BROWSER).status_code, 302)
            for header in ('HTTP_SEC_PURPOSE', 'HTTP_PURPOSE'):
                response = self.client.get(path, HTTP_USER_AGENT=BROWSER, **{header: 'prefetch'})
                self.assertEqual(response.status_code, 302)
        self.assertFalse(UsageDaily.objects.exists())

    def test_search_records_counts_and_categories_without_raw_text(self):
        self.client.get('/', {'q': 'private recipient message'}, HTTP_HX_REQUEST='true', HTTP_USER_AGENT=BROWSER, HTTP_REFERER='https://www.google.com/search?q=private-query', REMOTE_ADDR='192.0.2.123')
        row = UsageDaily.objects.get()
        self.assertEqual((row.event, row.source), ('catalogue_search', 'Google'))
        saved = str(list(UsageDaily.objects.values())) + str(list(RequestDaily.objects.values()))
        for private in ['private recipient', 'private-query', BROWSER, '192.0.2.123']:
            self.assertNotIn(private, saved)

    def test_bots_and_privacy_opt_outs_are_excluded_from_usage(self):
        for headers in [{'HTTP_USER_AGENT': 'Googlebot'}, {'HTTP_USER_AGENT': BROWSER, 'HTTP_DNT': '1'}, {'HTTP_USER_AGENT': BROWSER, 'HTTP_SEC_GPC': '1'}]:
            self.client.get('/', **headers)
            self.client.get('/go/whatsapp/', **headers)
        self.assertFalse(UsageDaily.objects.exists())

    def test_signed_in_owner_whatsapp_clicks_appear_after_dashboard_refresh(self):
        self.client.force_login(self.owner)
        dashboard = '/staff/insights/'
        self.assertEqual(self.client.get(dashboard).context['whatsapp_clicks'], 0)
        self.client.get('/', HTTP_USER_AGENT=BROWSER)
        self.client.get('/flowers/FH-002/', HTTP_USER_AGENT=BROWSER)
        product_link = '/go/whatsapp/FH-002/'
        self.assertEqual(self.client.get(product_link, HTTP_USER_AGENT=BROWSER, HTTP_SEC_GPC='1').status_code, 302)
        self.assertEqual(self.client.get(product_link, HTTP_USER_AGENT=BROWSER).status_code, 302)
        self.assertEqual(self.client.get('/go/whatsapp/', HTTP_USER_AGENT=BROWSER).status_code, 302)
        response = self.client.get(dashboard, HTTP_HX_REQUEST='true')
        self.assertEqual(response.context['whatsapp_clicks'], 2)
        self.assertEqual(response.context['views'], 0)
        flower = response.context['popular'][0]
        self.assertEqual((flower['product_code'], flower['whatsapp_clicks']), ('FH-002', 1))

    def test_insights_are_superuser_only_including_htmx(self):
        for headers in [{}, {'HTTP_HX_REQUEST': 'true'}]:
            self.assertEqual(self.client.get('/staff/insights/', **headers).status_code, 302)
        for user in [self.staff, self.customer]:
            self.client.force_login(user)
            for headers in [{}, {'HTTP_HX_REQUEST': 'true'}]:
                self.assertEqual(self.client.get('/staff/insights/', **headers).status_code, 403)
        self.client.force_login(self.staff)
        self.assertNotContains(self.client.get('/staff/'), 'Usage &amp; health')
        self.client.force_login(self.owner)
        self.assertContains(self.client.get('/staff/insights/'), 'Usage &amp; health')
        response = self.client.get('/staff/insights/', HTTP_HX_REQUEST='true')
        self.assertContains(response, 'id="insights-panel"')
        self.assertNotContains(response, '<!doctype html>')
        self.assertIn('no-store', response.headers['Cache-Control'])

    def test_superuser_dashboard_totals_and_monitor_status(self):
        self.client.get('/flowers/FH-001/', HTTP_USER_AGENT=BROWSER)
        for path in ('/go/whatsapp/', '/go/whatsapp/FH-001/', '/go/whatsapp/FH-001/'):
            self.client.get(path, HTTP_USER_AGENT=BROWSER)
        UsageDaily.objects.create(day=timezone.localdate() - timedelta(days=7), event='whatsapp_general',
                                  source='Direct / unknown', device='Mobile', count=5)
        UsageDaily.objects.create(day=timezone.localdate(), event='enquiry_submitted', product_code='FH-001', source='Direct / unknown', device='Mobile', count=1)
        MonitorCheck.objects.create(checked_at=timezone.now(), healthy=True, duration_ms=120, status_code=200)
        self.client.force_login(self.owner)
        response = self.client.get('/staff/insights/?days=7')
        self.assertEqual(response.context['views'], 1)
        self.assertEqual(response.context['enquiry_submissions'], 1)
        self.assertEqual(response.context['whatsapp_clicks'], 3)
        self.assertEqual(response.context['uptime'], 100)
        flower = response.context['popular'][0]
        self.assertEqual((flower['product_code'], flower['whatsapp_clicks'], flower['enquiry_submissions']),
                         ('FH-001', 2, 1))
        self.assertContains(response, 'WhatsApp enquiry clicks')
        self.assertContains(response, 'Website form submissions')
        response = self.client.get('/staff/insights/?days=30', HTTP_HX_REQUEST='true')
        self.assertEqual(response.context['whatsapp_clicks'], 8)

    def test_metrics_storage_failure_does_not_break_the_shop(self):
        with patch('shop.analytics.RequestDaily.objects.get_or_create', side_effect=OperationalError('locked')):
            with self.assertLogs('shop.analytics', level='WARNING'):
                self.assertEqual(self.client.get('/').status_code, 200)

    def test_server_errors_are_counted_without_storing_raw_paths(self):
        request = RequestFactory().get('/sensitive-value/?token=private')
        request.user = AnonymousUser()
        request.resolver_match = None
        response = InsightsMiddleware(lambda request: HttpResponse(status=500))(request)
        self.assertEqual(response.status_code, 500)
        metric = RequestDaily.objects.get()
        self.assertEqual((metric.status_code, metric.route, metric.count), (500, 'unmatched', 1))
        self.assertNotIn('sensitive-value', str(list(RequestDaily.objects.values())))

    @override_settings(INSIGHTS_ENABLED=False)
    def test_usage_collection_can_be_disabled(self):
        self.client.get('/', HTTP_USER_AGENT=BROWSER)
        self.assertEqual(self.client.get('/go/whatsapp/', HTTP_USER_AGENT=BROWSER).status_code, 302)
        self.assertEqual(UsageDaily.objects.count(), 0)
        self.assertEqual(RequestDaily.objects.count(), 0)


class MonitoringTests(TestCase):
    def response(self, body):
        response = MagicMock()
        response.__enter__.return_value = response
        response.status = 200
        response.read.return_value = body
        return response

    def test_monitor_checks_public_health_and_actual_store_content(self):
        with patch('shop.monitoring.urlopen', side_effect=[self.response(b'{"status":"ok"}'), self.response(b'<body data-storefront="flower-hunt">')]) as fetch:
            result = probe_store()
        self.assertTrue(result.healthy)
        self.assertEqual(fetch.call_count, 2)
        self.assertEqual(fetch.call_args_list[0].args[0].full_url, 'https://flower-hut.kingship.info/healthz/')

    def test_monitor_detects_login_or_maintenance_page(self):
        with patch('shop.monitoring.urlopen', side_effect=[self.response(b'{"status":"ok"}'), self.response(b'<body>Sign in</body>')]):
            result = probe_store()
        self.assertFalse(result.healthy)
        self.assertEqual(result.detail, 'Expected storefront content missing')

    def test_connection_failure_is_recorded_without_sensitive_exception_text(self):
        with patch('shop.monitoring.urlopen', side_effect=URLError('private network detail')):
            result = probe_store()
        self.assertFalse(result.healthy)
        self.assertNotIn('private', result.detail)

    def test_retention_removes_old_usage_and_checks(self):
        old = timezone.now() - timedelta(days=91)
        recent = timezone.now()
        for moment in [old, recent]:
            MonitorCheck.objects.create(checked_at=moment, healthy=True, duration_ms=1)
            UsageDaily.objects.create(day=timezone.localdate(moment), event='catalogue_view', source='Direct / unknown', device='Desktop', count=1)
            RequestDaily.objects.create(day=timezone.localdate(moment), route='shop:catalogue', status_code=200, count=1)
        prune_insights()
        self.assertEqual(MonitorCheck.objects.count(), 1)
        self.assertEqual(UsageDaily.objects.count(), 1)
        self.assertEqual(RequestDaily.objects.count(), 1)
