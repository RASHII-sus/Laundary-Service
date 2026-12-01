from flask_login import UserMixin

from app.extensions import db
from app.utils import utc_now


class User(UserMixin, db.Model):
    id = db.Column(db.Integer, primary_key=True)
    username = db.Column(db.String(80), unique=True, nullable=False)
    email = db.Column(db.String(120), unique=True, nullable=False)
    password_hash = db.Column(db.String(255), nullable=False)
    phone = db.Column(db.String(20), nullable=False)
    address = db.Column(db.Text, nullable=False)
    city = db.Column(db.String(50), nullable=False)
    created_at = db.Column(db.DateTime, default=utc_now)
    orders = db.relationship('Order', backref='customer', lazy=True)

    def get_id(self):
        return f'user_{self.id}'


class Admin(UserMixin, db.Model):
    id = db.Column(db.Integer, primary_key=True)
    username = db.Column(db.String(80), unique=True, nullable=False)
    email = db.Column(db.String(120), unique=True, nullable=False)
    password_hash = db.Column(db.String(255), nullable=False)
    role = db.Column(db.String(20), default='admin')  # admin, super_admin
    created_at = db.Column(db.DateTime, default=utc_now)
    last_login = db.Column(db.DateTime)

    def get_id(self):
        return f'admin_{self.id}'


class Order(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    service_type = db.Column(db.String(50), nullable=False)
    service_level = db.Column(db.String(20), nullable=False)
    bags = db.Column(db.Integer, nullable=False, default=1)
    pickup_date = db.Column(db.DateTime, nullable=False)
    pickup_time = db.Column(db.String(20), nullable=False)
    special_instructions = db.Column(db.Text)
    status = db.Column(db.String(20), default='scheduled')
    total_amount = db.Column(db.Float, nullable=False)
    payment_method = db.Column(db.String(20), nullable=False)
    payment_status = db.Column(db.String(20), default='pending')
    admin_notes = db.Column(db.Text)
    created_at = db.Column(db.DateTime, default=utc_now)
    updated_at = db.Column(db.DateTime, default=utc_now, onupdate=utc_now)
    status_logs = db.relationship(
        'OrderStatusLog',
        backref='order',
        lazy=True,
        order_by='OrderStatusLog.created_at.asc()',
        cascade='all, delete-orphan',
    )
    review = db.relationship(
        'Review',
        backref='order',
        uselist=False,
        lazy=True,
        cascade='all, delete-orphan',
    )


class OrderStatusLog(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    order_id = db.Column(db.Integer, db.ForeignKey('order.id'), nullable=False)
    status = db.Column(db.String(20), nullable=False)
    changed_by = db.Column(db.String(100), nullable=False)
    note = db.Column(db.String(255))
    created_at = db.Column(db.DateTime, default=utc_now)


class Review(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    order_id = db.Column(db.Integer, db.ForeignKey('order.id'), unique=True, nullable=False)
    rating = db.Column(db.Integer, nullable=False)
    comment = db.Column(db.String(300), nullable=False)
    created_at = db.Column(db.DateTime, default=utc_now)
    author = db.relationship('User', backref='reviews', lazy=True)
