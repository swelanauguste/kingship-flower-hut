import gzip
from datetime import datetime, timedelta, timezone as dt_timezone
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import MagicMock, patch
from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import RequestFactory, TestCase, override_settings
from django.utils import timezone
from .geolocation import client_address, locate_request
from .geoip_updates import database_status, update_database
from .models import LocationDaily
from .monitoring import prune_insights

BROWSER = 'Mozilla/5.0 Mobile Safari/604.1'
LOCATION = {'country_code': 'LC', 'country_name': 'Saint Lucia', 'city': 'Castries', 'status': 'located'}


@override_settings(GEOIP_TRUSTED_PROXY_CIDRS=['192.168.128.0/20'])
class ClientAddressTests(TestCase):
    def request(self, peer='192.168.128.3', **headers):
        return RequestFactory().get('/', REMOTE_ADDR=peer, **headers)

    def test_only_normalized_header_from_trusted_gateway_is_used(self):
        request = self.request(HTTP_X_FLOWER_HUNT_CLIENT_IP='8.8.8.8', HTTP_X_FORWARDED_FOR='1.1.1.1')
        self.assertEqual(str(client_address(request)), '8.8.8.8')
        request = self.request(peer='9.9.9.9', HTTP_X_FLOWER_HUNT_CLIENT_IP='8.8.8.8', HTTP_X_FORWARDED_FOR='1.1.1.1')
        self.assertEqual(str(client_address(request)), '9.9.9.9')

    def test_missing_or_malformed_normalized_header_cannot_fall_back_to_spoofed_xff(self):
        for value in ['', 'invalid', '8.8.8.8, 1.1.1.1']:
            request = self.request(HTTP_X_FLOWER_HUNT_CLIENT_IP=value, HTTP_X_FORWARDED_FOR='8.8.8.8')
            self.assertIsNone(client_address(request))

    def test_private_loopback_reserved_and_link_local_addresses_are_unknown(self):
        for value in ['127.0.0.1', '10.0.0.1', '192.0.2.1', '169.254.1.1', '::1', 'fe80::1']:
            self.assertIsNone(client_address(self.request(HTTP_X_FLOWER_HUNT_CLIENT_IP=value)))

    def test_ipv6_and_ipv4_mapped_addresses_are_supported(self):
        self.assertEqual(str(client_address(self.request(HTTP_X_FLOWER_HUNT_CLIENT_IP='2606:4700:4700::1111'))), '2606:4700:4700::1111')
        self.assertEqual(str(client_address(self.request(HTTP_X_FLOWER_HUNT_CLIENT_IP='::ffff:8.8.8.8'))), '8.8.8.8')

    def test_offline_lookup_returns_only_coarse_location_fields(self):
        reader = MagicMock()
        reader.__enter__.return_value = reader
        reader.get.return_value = {'country': {'iso_code': 'LC', 'names': {'en': 'Saint Lucia'}}, 'city': {'names': {'en': 'Castries'}}, 'location': {'latitude': 14.0, 'longitude': -61.0}}
        with patch('shop.geolocation.maxminddb.open_database', return_value=reader):
            result = locate_request(self.request(HTTP_X_FLOWER_HUNT_CLIENT_IP='8.8.8.8'))
        self.assertEqual(result, LOCATION)
        self.assertNotIn('8.8.8.8', str(result))
        self.assertNotIn('latitude', result)

    @override_settings(GEOIP_DATABASE_PATH='/missing/City.mmdb')
    def test_missing_database_does_not_break_usage(self):
        result = locate_request(self.request(HTTP_X_FLOWER_HUNT_CLIENT_IP='8.8.8.8'))
        self.assertEqual(result['status'], 'unavailable')
        self.assertEqual(result['country_name'], '')
        self.assertFalse(database_status()['available'])


@override_settings(INSIGHTS_ENABLED=True)
class LocationTotalsTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        call_command('seed_products', stdout=StringIO())
        cls.owner = get_user_model().objects.create_superuser('geo-owner', password=None)
        cls.staff = get_user_model().objects.create_user('geo-staff', is_staff=True)

    def test_page_views_accumulate_location_without_ip_or_coordinates(self):
        with patch('shop.analytics.locate_request', return_value=LOCATION):
            for _ in range(2):
                self.client.get('/flowers/FH-001/', HTTP_USER_AGENT=BROWSER, REMOTE_ADDR='8.8.8.8')
        row = LocationDaily.objects.get()
        self.assertEqual((row.country_name, row.city, row.count), ('Saint Lucia', 'Castries', 2))
        saved = str(list(LocationDaily.objects.values()))
        self.assertNotIn('8.8.8.8', saved)
        self.assertNotIn('latitude', saved)
        self.assertNotIn('longitude', saved)

    def test_opt_outs_bots_and_staff_do_not_trigger_geolocation(self):
        with patch('shop.analytics.locate_request') as lookup:
            for headers in [{'HTTP_USER_AGENT': 'Googlebot'}, {'HTTP_USER_AGENT': BROWSER, 'HTTP_DNT': '1'}, {'HTTP_USER_AGENT': BROWSER, 'HTTP_SEC_GPC': '1'}]:
                self.client.get('/', **headers)
            self.client.force_login(self.staff)
            self.client.get('/', HTTP_USER_AGENT=BROWSER)
            lookup.assert_not_called()
        self.assertEqual(LocationDaily.objects.count(), 0)

    def test_whatsapp_and_catalogue_actions_do_not_duplicate_geographic_page_views(self):
        with patch('shop.analytics.locate_request') as lookup:
            self.client.get('/go/whatsapp/FH-001/', HTTP_USER_AGENT=BROWSER)
            self.client.get('/?occasion=birthday', HTTP_USER_AGENT=BROWSER, HTTP_HX_REQUEST='true')
            lookup.assert_not_called()
        self.assertEqual(LocationDaily.objects.count(), 0)

    def test_location_dashboard_is_superuser_only_and_displays_totals(self):
        LocationDaily.objects.create(day=timezone.localdate(), count=3, **LOCATION)
        self.client.force_login(self.staff)
        self.assertEqual(self.client.get('/staff/insights/').status_code, 403)
        self.client.force_login(self.owner)
        response = self.client.get('/staff/insights/')
        self.assertContains(response, 'Saint Lucia')
        self.assertContains(response, 'Castries')
        self.assertContains(response, 'IP Geolocation by DB-IP')
        self.assertEqual(response.context['location_count'], 3)
        self.assertEqual(response.context['countries'][0]['total'], 3)
        response = self.client.get('/staff/insights/', HTTP_HX_REQUEST='true')
        self.assertContains(response, 'Castries')
        self.assertIn('no-store', response.headers['Cache-Control'])

    def test_location_retention_matches_other_analytics(self):
        for age in [91, 0]:
            LocationDaily.objects.create(day=timezone.localdate() - timedelta(days=age), count=1, **LOCATION)
        prune_insights()
        self.assertEqual(LocationDaily.objects.count(), 1)

    def test_privacy_page_discloses_transient_local_lookup(self):
        response = self.client.get('/privacy/')
        self.assertContains(response, 'Visitor IPs are not sent to a third-party geolocation API')
        self.assertContains(response, 'retain only daily location totals')


class GeoIPUpdateTests(TestCase):
    def test_corrupt_download_cannot_replace_existing_data(self):
        with TemporaryDirectory() as work:
            root = Path(work)
            existing = root / 'City.mmdb'
            existing.write_bytes(b'original database')
            archive = root / 'bad.gz'
            with gzip.open(archive, 'wb') as stream:
                stream.write(b'not a valid MMDB')
            with override_settings(GEOIP_DATABASE_PATH=existing):
                with self.assertRaises(CommandError):
                    call_command('update_geoip', archive=str(archive), stdout=StringIO())
            self.assertEqual(existing.read_bytes(), b'original database')

    def test_current_month_database_is_not_redownloaded(self):
        status = {'available': True, 'release': datetime.now(dt_timezone.utc).strftime('%Y-%m'), 'stale': False}
        with patch('shop.geoip_updates.database_status', return_value=status), patch('shop.geoip_updates.urlopen') as fetch:
            self.assertFalse(update_database())
            fetch.assert_not_called()
