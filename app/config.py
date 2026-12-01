import os
import secrets

SUPPORTED_CITIES = [
    'Karachi',
    'Lahore',
    'Islamabad',
    'Rawalpindi',
    'Faisalabad',
    'Multan',
    'Peshawar',
    'Quetta',
]

SERVICE_PRICES = {
    'wash_fold': 1500,
    'wash_iron': 2000,
    'dry_cleaning': 2500,
}

SERVICE_LEVELS = {
    'standard': 0,
    'express': 500,
}

PICKUP_TIME_SLOTS = [
    '09:00-11:00',
    '11:00-13:00',
    '13:00-15:00',
    '15:00-17:00',
    '17:00-19:00',
]

PAYMENT_METHODS = {'cod', 'card'}
ORDER_STATUSES = ['scheduled', 'picked_up', 'in_progress', 'ready', 'delivered', 'cancelled']
ACTIVE_STATUS_FLOW = ['scheduled', 'picked_up', 'in_progress', 'ready', 'delivered']
PAYMENT_STATUSES = ['pending', 'paid', 'failed']


class Config:
    SECRET_KEY = os.environ.get('SECRET_KEY') or secrets.token_hex(32)
    SQLALCHEMY_DATABASE_URI = os.environ.get('DATABASE_URL', 'sqlite:///laundry_service.db')
    SQLALCHEMY_TRACK_MODIFICATIONS = False
    SESSION_COOKIE_HTTPONLY = True
    SESSION_COOKIE_SAMESITE = 'Lax'
    CSRF_ENABLED = True
    RATE_LIMIT_ENABLED = True


class DevelopmentConfig(Config):
    DEBUG = True


class TestingConfig(Config):
    TESTING = True
    RATE_LIMIT_ENABLED = False


class ProductionConfig(Config):
    DEBUG = False
    SESSION_COOKIE_SECURE = os.environ.get('SESSION_COOKIE_SECURE', 'true').lower() == 'true'


CONFIG_MAP = {
    'development': DevelopmentConfig,
    'testing': TestingConfig,
    'production': ProductionConfig,
}
