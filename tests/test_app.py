from datetime import timedelta
import os
import re
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from werkzeug.security import generate_password_hash  # noqa: E402

from app import create_app  # noqa: E402
from app.extensions import db  # noqa: E402
from app.models import Admin, Order, User  # noqa: E402
from app.utils import RATE_LIMIT_MAX, pkt_now, reset_rate_limits, utc_now  # noqa: E402


class LaundryPakTestCase(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls._tmp_db = tempfile.NamedTemporaryFile(suffix='.db', delete=False)
        cls._tmp_db.close()
        cls.app = create_app(
            'testing',
            config_overrides={
                'SQLALCHEMY_DATABASE_URI': f'sqlite:///{cls._tmp_db.name}',
                'CSRF_ENABLED': True,
                'RATE_LIMIT_ENABLED': False,
            },
        )

    @classmethod
    def tearDownClass(cls):
        with cls.app.app_context():
            db.session.remove()
            db.engine.dispose()
        if os.path.exists(cls._tmp_db.name):
            try:
                os.remove(cls._tmp_db.name)
            except OSError:
                pass

    def setUp(self):
        self.app.config['CSRF_ENABLED'] = True
        self.app.config['RATE_LIMIT_ENABLED'] = False
        reset_rate_limits()

        with self.app.app_context():
            db.drop_all()
            db.create_all()

            admin = Admin(
                username='superadmin',
                email='admin@laundrypak.test',
                password_hash=generate_password_hash('AdminPass123'),
                role='super_admin',
            )
            staff_admin = Admin(
                username='staffadmin',
                email='staff@laundrypak.test',
                password_hash=generate_password_hash('StaffPass123'),
                role='admin',
            )
            user1 = User(
                username='alice',
                email='alice@example.com',
                password_hash=generate_password_hash('Secret123'),
                phone='+92 300 1112233',
                address='House 12, Street 4, F-7/2',
                city='Islamabad',
            )
            user2 = User(
                username='bilal',
                email='bilal@example.com',
                password_hash=generate_password_hash('Secret123'),
                phone='+92 321 9998877',
                address='Flat 4B, Clifton Block 5',
                city='Karachi',
            )
            db.session.add_all([admin, staff_admin, user1, user2])
            db.session.commit()
            self.user1_id = user1.id

        self.client = self.app.test_client()

    def _get_csrf(self, path='/login'):
        res = self.client.get(path)
        match = re.search(r'name="csrf_token"\s+value="([^"]+)"', res.get_data(as_text=True))
        if not match:
            match = re.search(r'name="csrf-token"\s+content="([^"]+)"', res.get_data(as_text=True))
        self.assertIsNotNone(match, f'CSRF token not found on {path}')
        return match.group(1)

    def _login_user(self, email='alice@example.com', password='Secret123'):
        token = self._get_csrf('/login')
        return self.client.post(
            '/login',
            data={'csrf_token': token, 'email': email, 'password': password},
            follow_redirects=True,
        )

    def _login_admin(self, email='admin@laundrypak.test', password='AdminPass123'):
        token = self._get_csrf('/admin/login')
        return self.client.post(
            '/admin/login',
            data={'csrf_token': token, 'email': email, 'password': password},
            follow_redirects=True,
        )

    def test_csrf_protection_blocks_missing_token(self):
        res = self.client.post('/login', data={'email': 'alice@example.com', 'password': 'Secret123'})
        self.assertEqual(res.status_code, 400)

        self._login_admin()
        res_api = self.client.post(
            '/admin/api/quick-update',
            json={'order_id': 1, 'status': 'ready'},
        )
        self.assertEqual(res_api.status_code, 400)
        self.assertFalse(res_api.get_json()['success'])

    def test_rate_limiting_blocks_repeated_bad_logins(self):
        self.app.config['RATE_LIMIT_ENABLED'] = True
        token = self._get_csrf('/login')
        for _ in range(RATE_LIMIT_MAX):
            res = self.client.post(
                '/login',
                data={'csrf_token': token, 'email': 'alice@example.com', 'password': 'wrong'},
            )
            self.assertEqual(res.status_code, 401)
        blocked = self.client.post(
            '/login',
            data={'csrf_token': token, 'email': 'alice@example.com', 'password': 'Secret123'},
        )
        self.assertEqual(blocked.status_code, 429)

    def test_registration_validation_and_success(self):
        token = self._get_csrf('/register')
        bad = self.client.post(
            '/register',
            data={
                'csrf_token': token,
                'username': 'ab',
                'email': 'not-an-email',
                'password': '123',
                'phone': 'bad',
                'address': 'x',
                'city': 'Atlantis',
            },
        )
        self.assertEqual(bad.status_code, 400)

        good = self.client.post(
            '/register',
            data={
                'csrf_token': token,
                'username': 'zara_k',
                'email': 'zara@example.com',
                'password': 'StrongPassword1',
                'phone': '+92 300 4567890',
                'address': '14-B Gulberg III',
                'city': 'Lahore',
            },
            follow_redirects=True,
        )
        self.assertEqual(good.status_code, 200)
        self.assertIn(b'Registration successful', good.data)

    def test_authorization_separation(self):
        api_unauth = self.client.get('/api/order-status/1')
        self.assertEqual(api_unauth.status_code, 401)

        adm_unauth = self.client.get('/admin/dashboard')
        self.assertEqual(adm_unauth.status_code, 302)
        self.assertIn('/admin/login', adm_unauth.location)

        self._login_user()
        self.assertEqual(self.client.get('/admin/dashboard').status_code, 302)
        token = self._get_csrf('/dashboard')
        res_api = self.client.post(
            '/admin/api/quick-update',
            json={'order_id': 1, 'status': 'ready'},
            headers={'X-CSRFToken': token},
        )
        self.assertEqual(res_api.status_code, 403)

    def test_schedule_pickup_validation_and_card_checkout_flow(self):
        self._login_user()
        token = self._get_csrf('/schedule-pickup')
        tomorrow = (pkt_now().date() + timedelta(days=1)).strftime('%Y-%m-%d')
        yesterday = (pkt_now().date() - timedelta(days=1)).strftime('%Y-%m-%d')

        bad = self.client.post(
            '/schedule-pickup',
            data={
                'csrf_token': token,
                'service_type': 'unknown',
                'service_level': 'express',
                'bags': '99',
                'pickup_date': yesterday,
                'pickup_time': '25:00-26:00',
                'payment_method': 'bitcoin',
            },
        )
        self.assertEqual(bad.status_code, 400)

        ok = self.client.post(
            '/schedule-pickup',
            data={
                'csrf_token': token,
                'service_type': 'wash_iron',
                'service_level': 'express',
                'bags': '2',
                'pickup_date': tomorrow,
                'pickup_time': '11:00-13:00',
                'special_instructions': 'Fold shirts carefully',
                'payment_method': 'card',
            },
            follow_redirects=False,
        )
        self.assertEqual(ok.status_code, 302)
        self.assertIn('/checkout/', ok.location)

        with self.app.app_context():
            order = Order.query.first()
            self.assertEqual(order.total_amount, 5000.0)
            self.assertEqual(order.bags, 2)
            self.assertEqual(order.payment_status, 'pending')
            order_id = order.id

        chk_token = self._get_csrf(f'/checkout/{order_id}')
        bad_card = self.client.post(
            f'/checkout/{order_id}',
            data={
                'csrf_token': chk_token,
                'cardholder_name': 'Alice',
                'card_number': '4111 1111 1111 1112',
                'expiry': '12/29',
                'cvv': '123',
            },
        )
        self.assertEqual(bad_card.status_code, 400)

        good_card = self.client.post(
            f'/checkout/{order_id}',
            data={
                'csrf_token': chk_token,
                'cardholder_name': 'Alice',
                'card_number': '4111 1111 1111 1111',
                'expiry': '12/29',
                'cvv': '123',
            },
            follow_redirects=True,
        )
        self.assertEqual(good_card.status_code, 200)
        self.assertIn(b'PKR 5,000', good_card.data)

        with self.app.app_context():
            order = db.session.get(Order, order_id)
            self.assertEqual(order.payment_status, 'paid')

        self.client.post('/logout', data={'csrf_token': chk_token})
        self._login_user('bilal@example.com', 'Secret123')
        self.assertEqual(self.client.get(f'/track-order/{order_id}').status_code, 404)
        self.assertEqual(self.client.get(f'/checkout/{order_id}').status_code, 404)
        self.assertEqual(self.client.get(f'/api/order-status/{order_id}').status_code, 404)

    def test_order_cancellation_and_live_status_api(self):
        self._login_user()
        token = self._get_csrf('/schedule-pickup')
        tomorrow = (pkt_now().date() + timedelta(days=1)).strftime('%Y-%m-%d')

        self.client.post(
            '/schedule-pickup',
            data={
                'csrf_token': token,
                'service_type': 'wash_fold',
                'service_level': 'standard',
                'bags': '1',
                'pickup_date': tomorrow,
                'pickup_time': '09:00-11:00',
                'payment_method': 'cod',
            },
        )

        with self.app.app_context():
            order_id = Order.query.first().id

        status_res = self.client.get(f'/api/order-status/{order_id}')
        self.assertEqual(status_res.status_code, 200)
        payload = status_res.get_json()
        self.assertTrue(payload['success'])
        self.assertEqual(payload['status'], 'scheduled')
        self.assertGreaterEqual(len(payload['logs']), 1)

        cancel_res = self.client.post(
            f'/order/{order_id}/cancel',
            data={'csrf_token': token},
            follow_redirects=True,
        )
        self.assertEqual(cancel_res.status_code, 200)
        self.assertIn(b'Order Cancelled', cancel_res.data)

        cancel_again = self.client.post(
            f'/order/{order_id}/cancel',
            data={'csrf_token': token},
        )
        self.assertEqual(cancel_again.status_code, 400)

    def test_admin_analytics_quick_update_and_pkt_stats(self):
        with self.app.app_context():
            now_utc = utc_now()
            o1 = Order(
                user_id=self.user1_id,
                service_type='dry_cleaning',
                service_level='express',
                bags=1,
                pickup_date=now_utc + timedelta(days=1),
                pickup_time='13:00-15:00',
                status='delivered',
                total_amount=3000.0,
                payment_method='card',
                payment_status='paid',
                created_at=now_utc - timedelta(hours=12),
                updated_at=now_utc,
            )
            o2 = Order(
                user_id=self.user1_id,
                service_type='wash_fold',
                service_level='standard',
                bags=1,
                pickup_date=now_utc + timedelta(days=1),
                pickup_time='15:00-17:00',
                status='scheduled',
                total_amount=1500.0,
                payment_method='cod',
                payment_status='paid',
                created_at=now_utc,
                updated_at=now_utc,
            )
            db.session.add_all([o1, o2])
            db.session.commit()
            o2_id = o2.id

        self._login_admin()

        analytics_res = self.client.get('/admin/analytics')
        self.assertEqual(analytics_res.status_code, 200)
        self.assertIn(b'100.0%', analytics_res.data)
        self.assertIn(b'PKR 4,500', analytics_res.data)

        stats_res = self.client.get('/admin/api/dashboard-stats')
        self.assertEqual(stats_res.status_code, 200)
        stats = stats_res.get_json()
        self.assertEqual(stats['total_orders'], 2)
        self.assertEqual(stats['pending_orders'], 1)
        self.assertGreaterEqual(stats['revenue_today'], 1500.0)

        token = self._get_csrf('/admin/orders')
        bad_upd = self.client.post(
            '/admin/api/quick-update',
            json={'order_id': o2_id, 'status': 'bogus_status'},
            headers={'X-CSRFToken': token},
        )
        self.assertEqual(bad_upd.status_code, 400)

        ok_upd = self.client.post(
            '/admin/api/quick-update',
            json={'order_id': o2_id, 'status': 'picked_up'},
            headers={'X-CSRFToken': token},
        )
        self.assertEqual(ok_upd.status_code, 200)
        self.assertTrue(ok_upd.get_json()['success'])

    def test_admin_settings_rbac_and_customer_password_change(self):
        self._login_admin('staff@laundrypak.test', 'StaffPass123')
        token = self._get_csrf('/admin/settings')
        denied = self.client.post(
            '/admin/settings',
            data={
                'csrf_token': token,
                'action': 'create_admin',
                'staff_username': 'newadmin',
                'staff_email': 'new@laundrypak.test',
                'staff_password': 'NewPassword123',
                'staff_role': 'admin',
            },
        )
        self.assertEqual(denied.status_code, 403)
        self.client.post('/admin/logout', data={'csrf_token': token})

        self._login_admin('admin@laundrypak.test', 'AdminPass123')
        token = self._get_csrf('/admin/settings')
        dup = self.client.post(
            '/admin/settings',
            data={
                'csrf_token': token,
                'action': 'update_profile',
                'username': 'superadmin',
                'email': 'staff@laundrypak.test',
            },
        )
        self.assertEqual(dup.status_code, 400)

        created = self.client.post(
            '/admin/settings',
            data={
                'csrf_token': token,
                'action': 'create_admin',
                'staff_username': 'ops_lead',
                'staff_email': 'ops@laundrypak.test',
                'staff_password': 'OpsPassword123',
                'staff_role': 'admin',
            },
            follow_redirects=True,
        )
        self.assertEqual(created.status_code, 200)
        self.assertIn(b'ops_lead', created.data)
        self.client.post('/admin/logout', data={'csrf_token': token})

        self._login_user()
        cust_token = self._get_csrf('/account')
        wrong_pw = self.client.post(
            '/change-password',
            data={
                'csrf_token': cust_token,
                'current_password': 'WrongPassword',
                'new_password': 'NewSecret123',
                'confirm_password': 'NewSecret123',
            },
        )
        self.assertEqual(wrong_pw.status_code, 400)

        ok_pw = self.client.post(
            '/change-password',
            data={
                'csrf_token': cust_token,
                'current_password': 'Secret123',
                'new_password': 'NewSecret123',
                'confirm_password': 'NewSecret123',
            },
            follow_redirects=True,
        )
        self.assertEqual(ok_pw.status_code, 200)
        self.assertIn(b'Password updated successfully', ok_pw.data)

    def test_reviews_row_and_submission(self):
        home_res = self.client.get('/')
        self.assertEqual(home_res.status_code, 200)
        self.assertIn(b'review-marquee-track', home_res.data)
        self.assertIn(b'Ayesha Siddiqui', home_res.data)

        with self.app.app_context():
            now_utc = utc_now()
            scheduled_order = Order(
                user_id=self.user1_id,
                service_type='wash_fold',
                service_level='standard',
                bags=1,
                pickup_date=now_utc + timedelta(days=1),
                pickup_time='09:00-11:00',
                status='scheduled',
                total_amount=1500.0,
                payment_method='cod',
                payment_status='pending',
            )
            delivered_order = Order(
                user_id=self.user1_id,
                service_type='wash_iron',
                service_level='express',
                bags=1,
                pickup_date=now_utc + timedelta(days=1),
                pickup_time='11:00-13:00',
                status='delivered',
                total_amount=2500.0,
                payment_method='card',
                payment_status='paid',
            )
            db.session.add_all([scheduled_order, delivered_order])
            db.session.commit()
            sched_id = scheduled_order.id
            deliv_id = delivered_order.id

        self._login_user()
        token = self._get_csrf(f'/track-order/{deliv_id}')

        not_delivered = self.client.post(
            f'/order/{sched_id}/review',
            data={'csrf_token': token, 'rating': '5', 'comment': 'Too early to review'},
        )
        self.assertEqual(not_delivered.status_code, 400)

        bad_rating = self.client.post(
            f'/order/{deliv_id}/review',
            data={'csrf_token': token, 'rating': '9', 'comment': 'Great service!'},
        )
        self.assertEqual(bad_rating.status_code, 400)

        ok_review = self.client.post(
            f'/order/{deliv_id}/review',
            data={
                'csrf_token': token,
                'rating': '5',
                'comment': 'Super crisp ironing and punctual doorstep delivery!',
            },
            follow_redirects=True,
        )
        self.assertEqual(ok_review.status_code, 200)
        self.assertIn(b'Your Submitted Review', ok_review.data)

        dup_review = self.client.post(
            f'/order/{deliv_id}/review',
            data={'csrf_token': token, 'rating': '4', 'comment': 'Trying again'},
        )
        self.assertEqual(dup_review.status_code, 400)

        home_after = self.client.get('/')
        self.assertIn(b'Super crisp ironing and punctual doorstep delivery!', home_after.data)


if __name__ == '__main__':
    unittest.main()
