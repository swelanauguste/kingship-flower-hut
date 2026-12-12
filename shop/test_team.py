from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.test import Client, TestCase
from django.utils import timezone

from .models import EnquiryActivity, Order, OrderActivity, StaffEnquiry, StoreSettings


class TeamTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        StoreSettings.objects.create(workflows_enabled=True)
        User = get_user_model()
        cls.owner = User.objects.create_superuser('owner', password='OwnerPass!46')
        cls.manager = User.objects.create_user('manager', is_staff=True)
        cls.manager.groups.add(Group.objects.get(name='Managers'))
        cls.staff = User.objects.create_user('employee', is_staff=True)
        cls.customer = User.objects.create_user('customer')
        cls.enquiry = StaffEnquiry.objects.create(customer_name='Example', product_name='Custom', created_by=cls.staff)
        EnquiryActivity.objects.create(enquiry=cls.enquiry, actor=cls.staff, kind='note', body='Staff follow-up <script>unsafe</script>')
        cls.order = Order.objects.create(enquiry=cls.enquiry, customer_name='Example', product_name='Custom', quantity=1,
                                        preferred_date=timezone.localdate(), fulfilment='collection', agreed_total=50, created_by=cls.staff)
        OrderActivity.objects.create(order=cls.order, actor=cls.staff, body='Confirmed → Preparing')
        OrderActivity.objects.create(order=cls.order, actor=cls.manager, body='Other employee activity')

    def account_data(self, **changes):
        return {'username': 'new-employee', 'first_name': 'New', 'last_name': 'Employee', 'email': 'employee@example.com',
                'password1': 'River!Bouquet528', 'password2': 'River!Bouquet528', **changes}

    def test_manager_and_superuser_access_and_navigation(self):
        for user in [self.manager, self.owner]:
            self.client.force_login(user)
            for url in ['/staff/team/', '/staff/team/new/', f'/staff/team/{self.staff.pk}/']:
                response = self.client.get(url)
                self.assertEqual(response.status_code, 200)
                self.assertIn('no-store', response.headers['Cache-Control'])
                self.assertEqual(response.headers['X-Robots-Tag'], 'noindex, nofollow')
            self.assertContains(self.client.get('/staff/'), 'Staff &amp; progress')
        self.assertContains(self.client.get('/staff/team/'), 'Manager')

    def test_regular_staff_cannot_read_or_create_accounts(self):
        self.client.force_login(self.staff)
        for url in ['/staff/team/', '/staff/team/new/', f'/staff/team/{self.staff.pk}/']:
            self.assertEqual(self.client.get(url).status_code, 403)
            self.assertEqual(self.client.get(url, HTTP_HX_REQUEST='true').status_code, 403)
            self.assertEqual(self.client.post(url, self.account_data()).status_code, 403 if url.endswith('/new/') else 405)
        self.assertNotContains(self.client.get('/staff/'), 'Staff &amp; progress')
        self.assertFalse(get_user_model().objects.filter(username='new-employee').exists())

    def test_public_nonstaff_and_inactive_users_denied(self):
        self.manager.is_active = False
        self.manager.save()
        for user in [None, self.customer, self.manager]:
            self.client.logout()
            if user:
                self.client.force_login(user)
            for url in ['/staff/team/', '/staff/team/new/', f'/staff/team/{self.staff.pk}/']:
                self.assertEqual(self.client.get(url).status_code, 302)
                self.assertEqual(self.client.post(url, self.account_data()).status_code, 302)

    def test_manager_creates_staff_without_privilege_escalation(self):
        self.client.force_login(self.manager)
        self.assertNotIn('role', self.client.get('/staff/team/new/').context['form'].fields)
        response = self.client.post('/staff/team/new/', self.account_data(
            role='manager', is_superuser='on', groups=[Group.objects.get(name='Managers').pk],
            user_permissions=['shop.manage_staff'], is_staff='off', is_active='off'))
        self.assertRedirects(response, '/staff/team/')
        user = get_user_model().objects.get(username='new-employee')
        self.assertTrue(user.is_staff)
        self.assertTrue(user.is_active)
        self.assertFalse(user.is_superuser)
        self.assertFalse(user.has_perm('shop.manage_staff'))
        self.assertFalse(user.groups.exists())
        self.assertFalse(user.user_permissions.exists())
        self.assertTrue(user.check_password('River!Bouquet528'))
        self.client.logout()
        response = self.client.post('/staff/login/', {'username': user.username, 'password': 'River!Bouquet528'})
        self.assertEqual(response.status_code, 302)
        self.assertEqual(self.client.get('/staff/').status_code, 200)

    def test_owner_can_create_manager_or_regular_staff(self):
        self.client.force_login(self.owner)
        for role in ['manager', 'staff']:
            response = self.client.post('/staff/team/new/', self.account_data(username=f'new-{role}', role=role))
            self.assertRedirects(response, '/staff/team/')
            user = get_user_model().objects.get(username=f'new-{role}')
            self.assertEqual(user.has_perm('shop.manage_staff'), role == 'manager')
            self.assertFalse(user.is_superuser)

    def test_validation_leaves_no_partial_accounts(self):
        self.client.force_login(self.manager)
        for changes, field in [({'password2': 'different'}, 'password2'), ({'password1': '123', 'password2': '123'}, 'password2'),
                               ({'username': self.staff.username}, 'username'), ({'username': ''}, 'username')]:
            response = self.client.post('/staff/team/new/', self.account_data(**changes))
            self.assertIn(field, response.context['form'].errors)
        self.assertFalse(get_user_model().objects.filter(username='new-employee').exists())

    def test_progress_filters_actor_escapes_notes_and_links_to_current_records(self):
        self.client.force_login(self.manager)
        response = self.client.get(f'/staff/team/{self.staff.pk}/')
        self.assertEqual(response.context['enquiry_count'], 1)
        self.assertEqual(response.context['order_count'], 1)
        self.assertContains(response, 'Staff follow-up &lt;script&gt;')
        self.assertNotContains(response, 'Other employee activity')
        self.assertContains(response, f'/staff/enquiries/{self.enquiry.pk}/')
        self.assertContains(response, f'/staff/orders/{self.order.pk}/')
        self.assertEqual(self.client.get(f'/staff/team/{self.customer.pk}/').status_code, 404)
        self.assertEqual(self.client.get(f'/staff/team/{self.manager.pk}/').context['enquiry_count'], 0)

    def test_pagination_does_not_duplicate_counts(self):
        EnquiryActivity.objects.bulk_create([
            EnquiryActivity(enquiry=self.enquiry, actor=self.staff, kind='note', body=f'Follow-up {i}') for i in range(25)
        ])
        self.client.force_login(self.manager)
        response = self.client.get(f'/staff/team/{self.staff.pk}/?enquiries_page=2')
        self.assertEqual(response.context['enquiry_count'], 1)
        self.assertEqual(len(response.context['enquiry_page']), 6)
        self.assertEqual(response.context['enquiry_page'].number, 2)

    def test_role_revocation_removes_access(self):
        self.client.force_login(self.manager)
        self.manager.groups.clear()
        self.assertEqual(self.client.get('/staff/team/').status_code, 403)
        self.assertEqual(self.client.post('/staff/team/new/', self.account_data()).status_code, 403)

    def test_managers_do_not_gain_superuser_functions(self):
        self.client.force_login(self.manager)
        self.assertEqual(self.client.get('/staff/insights/').status_code, 403)
        self.assertEqual(self.client.get('/staff/payments/99999/void/').status_code, 403)
        self.assertEqual(self.client.get('/admin/auth/user/').status_code, 403)

    def test_creation_requires_csrf_and_rejects_unsupported_methods(self):
        client = Client(enforce_csrf_checks=True)
        client.force_login(self.manager)
        self.assertEqual(client.post('/staff/team/new/', self.account_data()).status_code, 403)
        self.client.force_login(self.owner)
        self.assertEqual(self.client.put('/staff/team/new/', self.account_data()).status_code, 405)
