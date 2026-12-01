from collections import defaultdict
from datetime import datetime, time, timedelta, timezone
import os
import re
import time as time_module

from flask import current_app, request
from sqlalchemy import inspect, text
from werkzeug.security import generate_password_hash

from app.extensions import db

PKT = timezone(timedelta(hours=5))
EMAIL_RE = re.compile(r'^[^@\s]+@[^@\s]+\.[^@\s]+$')
PHONE_RE = re.compile(r'^[+\d][\d\s-]{7,19}$')

_LOGIN_ATTEMPTS = defaultdict(list)
RATE_LIMIT_MAX = 10
RATE_LIMIT_WINDOW = 300  # 5 minutes

FEATURED_REVIEWS = [
    {
        'name': 'Ayesha Siddiqui',
        'city': 'Lahore',
        'service': 'Wash & Iron',
        'rating': 5,
        'comment': 'Picked up right on time from Gulberg and every kurta came back crisp, neatly pressed, and smelling fresh.',
        'verified': True,
    },
    {
        'name': 'Hamza Tariq',
        'city': 'Karachi',
        'service': 'Dry Cleaning',
        'rating': 5,
        'comment': 'Trusted them with two wedding sherwanis and a wool blazer. Spotless finishing and live status updates.',
        'verified': True,
    },
    {
        'name': 'Zainab Malik',
        'city': 'Islamabad',
        'service': 'Wash & Fold',
        'rating': 5,
        'comment': 'Express 24-hour service saved my travel week in F-7. Easy COD checkout and super polite rider.',
        'verified': True,
    },
    {
        'name': 'Usman Farooq',
        'city': 'Rawalpindi',
        'service': 'Wash & Iron',
        'rating': 4,
        'comment': 'Transparent PKR per-bag pricing with zero surprise charges. Tracking page updates cleanly.',
        'verified': True,
    },
    {
        'name': 'Mahnoor Raza',
        'city': 'Faisalabad',
        'service': 'Dry Cleaning',
        'rating': 5,
        'comment': 'Delicate silk dupattas were handled with real care and delivered safely packed in garment covers.',
        'verified': True,
    },
    {
        'name': 'Saad Qureshi',
        'city': 'Multan',
        'service': 'Wash & Fold',
        'rating': 5,
        'comment': 'Weekly 2-bag subscription routine made effortless. Clothes arrive sorted and ready for the wardrobe.',
        'verified': True,
    },
]


def utc_now():
    """Return current UTC datetime as naive datetime for consistent SQLite storage."""
    return datetime.now(timezone.utc).replace(tzinfo=None)


def pkt_now():
    """Return current Pakistan Standard Time (UTC+5) aware datetime."""
    return datetime.now(PKT)


def to_pkt(dt):
    """Convert a stored naive-UTC (or aware) datetime to PKT."""
    if dt is None:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(PKT)


def pkt_today_bounds_utc():
    """Return (start_utc, end_utc) naive UTC bounds covering today's date in PKT."""
    today_pkt = pkt_now().date()
    start_pkt = datetime.combine(today_pkt, time.min, tzinfo=PKT)
    end_pkt = start_pkt + timedelta(days=1)
    return (
        start_pkt.astimezone(timezone.utc).replace(tzinfo=None),
        end_pkt.astimezone(timezone.utc).replace(tzinfo=None),
    )


def luhn_valid(card_digits):
    """Validate payment card number using the Luhn checksum algorithm."""
    if not card_digits.isdigit() or not (13 <= len(card_digits) <= 19):
        return False
    total = 0
    for idx, ch in enumerate(card_digits[::-1]):
        n = int(ch)
        if idx % 2 == 1:
            n *= 2
            if n > 9:
                n -= 9
        total += n
    return total % 10 == 0


def is_rate_limited(scope):
    if not current_app.config.get('RATE_LIMIT_ENABLED', True):
        return False
    ip = request.remote_addr or 'local'
    now = time_module.monotonic()
    key = (scope, ip)
    _LOGIN_ATTEMPTS[key] = [t for t in _LOGIN_ATTEMPTS[key] if now - t < RATE_LIMIT_WINDOW]
    return len(_LOGIN_ATTEMPTS[key]) >= RATE_LIMIT_MAX


def record_failed_login(scope):
    if not current_app.config.get('RATE_LIMIT_ENABLED', True):
        return
    ip = request.remote_addr or 'local'
    _LOGIN_ATTEMPTS[(scope, ip)].append(time_module.monotonic())


def clear_failed_logins(scope):
    ip = request.remote_addr or 'local'
    _LOGIN_ATTEMPTS.pop((scope, ip), None)


def reset_rate_limits():
    _LOGIN_ATTEMPTS.clear()


def ensure_schema():
    """Create tables and safely migrate existing SQLite schemas without data loss."""
    db.create_all()
    inspector = inspect(db.engine)
    if 'order' in inspector.get_table_names():
        columns = {col['name'] for col in inspector.get_columns('order')}
        if 'bags' not in columns:
            db.session.execute(
                text('ALTER TABLE "order" ADD COLUMN bags INTEGER NOT NULL DEFAULT 1')
            )
            db.session.commit()


def seed_admin_from_env():
    """Seed an initial super_admin only when ADMIN_EMAIL & ADMIN_PASSWORD env vars are provided."""
    from app.models import Admin

    email = os.environ.get('ADMIN_EMAIL', '').strip().lower()
    password = os.environ.get('ADMIN_PASSWORD', '')
    username = os.environ.get('ADMIN_USERNAME', 'admin').strip()

    if not email or not password:
        return False
    if Admin.query.filter_by(email=email).first():
        return False

    admin = Admin(
        username=username,
        email=email,
        password_hash=generate_password_hash(password),
        role='super_admin',
    )
    db.session.add(admin)
    db.session.commit()
    return True
