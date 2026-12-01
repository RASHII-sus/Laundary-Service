import re

from flask import Blueprint, flash, redirect, render_template, request, url_for
from flask_login import current_user, login_required, login_user, logout_user
from werkzeug.security import check_password_hash, generate_password_hash

from app.config import SUPPORTED_CITIES
from app.extensions import db
from app.models import Admin, User
from app.utils import (
    EMAIL_RE,
    PHONE_RE,
    clear_failed_logins,
    is_rate_limited,
    record_failed_login,
)

auth_bp = Blueprint('auth', __name__)


@auth_bp.route('/register', methods=['GET', 'POST'])
def register():
    if current_user.is_authenticated:
        return redirect(
            url_for('admin.dashboard' if isinstance(current_user, Admin) else 'main.dashboard')
        )

    if request.method == 'POST':
        username = request.form.get('username', '').strip()
        email = request.form.get('email', '').strip().lower()
        password = request.form.get('password', '')
        phone = request.form.get('phone', '').strip()
        address = request.form.get('address', '').strip()
        city = request.form.get('city', '').strip()

        errors = []
        if not (3 <= len(username) <= 80) or not re.match(r'^[\w.-]+$', username):
            errors.append('Username must be 3–80 characters (letters, numbers, _, ., -).')
        if not EMAIL_RE.match(email) or len(email) > 120:
            errors.append('Please enter a valid email address.')
        if len(password) < 6:
            errors.append('Password must be at least 6 characters long.')
        if not PHONE_RE.match(phone):
            errors.append('Please enter a valid phone number (e.g. +92 300 1234567).')
        if len(address) < 5 or len(address) > 500:
            errors.append('Please enter a complete pickup/delivery address (5–500 characters).')
        if city not in SUPPORTED_CITIES:
            errors.append('Please select a supported city.')

        if errors:
            for err in errors:
                flash(err, 'error')
            return render_template('register.html', cities=SUPPORTED_CITIES, form=request.form), 400

        if User.query.filter_by(email=email).first():
            flash('Email is already registered!', 'error')
            return render_template('register.html', cities=SUPPORTED_CITIES, form=request.form), 400

        if User.query.filter_by(username=username).first():
            flash('Username is already taken!', 'error')
            return render_template('register.html', cities=SUPPORTED_CITIES, form=request.form), 400

        user = User(
            username=username,
            email=email,
            password_hash=generate_password_hash(password),
            phone=phone,
            address=address,
            city=city,
        )
        db.session.add(user)
        db.session.commit()

        flash('Registration successful! Please log in.', 'success')
        return redirect(url_for('auth.login'))

    return render_template('register.html', cities=SUPPORTED_CITIES, form={})


@auth_bp.route('/login', methods=['GET', 'POST'])
def login():
    if current_user.is_authenticated:
        return redirect(
            url_for('admin.dashboard' if isinstance(current_user, Admin) else 'main.dashboard')
        )

    if request.method == 'POST':
        if is_rate_limited('customer_login'):
            flash('Too many failed login attempts. Please wait a few minutes and try again.', 'error')
            return render_template('login.html'), 429

        email = request.form.get('email', '').strip().lower()
        password = request.form.get('password', '')

        if not email or not password:
            flash('Email and password are required.', 'error')
            return render_template('login.html'), 400

        user = User.query.filter_by(email=email).first()
        if user and check_password_hash(user.password_hash, password):
            clear_failed_logins('customer_login')
            login_user(user)
            flash(f'Welcome back, {user.username}!', 'success')
            return redirect(url_for('main.dashboard'))

        record_failed_login('customer_login')
        flash('Invalid email or password!', 'error')
        return render_template('login.html'), 401

    return render_template('login.html')


@auth_bp.route('/logout', methods=['POST'])
@login_required
def logout():
    logout_user()
    flash('You have been logged out.', 'info')
    return redirect(url_for('main.home'))
