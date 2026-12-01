from datetime import datetime, timedelta
import os
import secrets

import click
from flask import Flask, flash, jsonify, redirect, render_template, request, session, url_for
from werkzeug.security import generate_password_hash

from app.config import CONFIG_MAP, Config
from app.extensions import db, login_manager
from app.models import Admin, User
from app.routes import admin_bp, auth_bp, main_bp
from app.utils import ensure_schema, pkt_now, seed_admin_from_env, to_pkt

_INITIALIZED_URIS = set()


def get_csrf_token():
    """Return or lazily generate the session CSRF token."""
    token = session.get('_csrf_token')
    if not token:
        token = secrets.token_urlsafe(32)
        session['_csrf_token'] = token
    return token


def create_app(config_name=None, config_overrides=None):
    """Application factory creating and configuring the Flask instance."""
    app = Flask(__name__, instance_relative_config=True)

    env_name = config_name or os.environ.get('FLASK_ENV', 'development').lower()
    cfg_class = CONFIG_MAP.get(env_name, Config)
    app.config.from_object(cfg_class)

    if config_overrides:
        app.config.update(config_overrides)

    os.makedirs(app.instance_path, exist_ok=True)

    db.init_app(app)
    login_manager.init_app(app)

    @login_manager.user_loader
    def load_user(user_id):
        if not user_id or '_' not in user_id:
            return None
        prefix, raw_id = user_id.split('_', 1)
        try:
            actual_id = int(raw_id)
        except ValueError:
            return None
        if prefix == 'user':
            return db.session.get(User, actual_id)
        if prefix == 'admin':
            return db.session.get(Admin, actual_id)
        return None

    @login_manager.unauthorized_handler
    def handle_unauthorized():
        if request.path.startswith('/api/') or request.path.startswith('/admin/api/'):
            return jsonify({'success': False, 'error': 'Authentication required'}), 401
        if request.path.startswith('/admin'):
            flash('Please sign in with an admin account.', 'warning')
            return redirect(url_for('admin.login'))
        flash('Please log in to continue.', 'warning')
        return redirect(url_for('auth.login'))

    @app.before_request
    def _init_and_protect():
        uri = app.config.get('SQLALCHEMY_DATABASE_URI')
        if uri not in _INITIALIZED_URIS:
            ensure_schema()
            _INITIALIZED_URIS.add(uri)

        if request.method in ('POST', 'PUT', 'PATCH', 'DELETE') and app.config.get(
            'CSRF_ENABLED', True
        ):
            expected = session.get('_csrf_token', '')
            provided = (
                request.form.get('csrf_token')
                or request.headers.get('X-CSRFToken')
                or ''
            )
            if not expected or not secrets.compare_digest(expected, provided):
                if (
                    request.is_json
                    or request.path.startswith('/api/')
                    or request.path.startswith('/admin/api/')
                ):
                    return (
                        jsonify({'success': False, 'error': 'Invalid or missing CSRF token'}),
                        400,
                    )
                flash(
                    'Your session expired or security token was invalid. Please try again.',
                    'error',
                )
                return render_template('error_csrf.html'), 400

    app.register_blueprint(auth_bp)
    app.register_blueprint(main_bp)
    app.register_blueprint(admin_bp)

    @app.errorhandler(404)
    def not_found_error(_error):
        if request.path.startswith('/api/') or request.path.startswith('/admin/api/'):
            return jsonify({'success': False, 'error': 'Resource not found'}), 404
        return render_template('404.html'), 404

    @app.template_filter('currency')
    def currency_filter(amount):
        return f'PKR {amount:,.0f}'

    @app.template_filter('pkt_time')
    def pkt_time_filter(dt, fmt='%b %d, %Y at %I:%M %p'):
        converted = to_pkt(dt)
        return converted.strftime(fmt) if converted else ''

    @app.template_filter('status_color')
    def status_color_filter(status):
        colors = {
            'scheduled': 'text-amber-700 bg-amber-100 border-amber-200',
            'picked_up': 'text-sky-700 bg-sky-100 border-sky-200',
            'in_progress': 'text-violet-700 bg-violet-100 border-violet-200',
            'ready': 'text-emerald-700 bg-emerald-100 border-emerald-200',
            'delivered': 'text-slate-700 bg-slate-100 border-slate-200',
            'cancelled': 'text-rose-700 bg-rose-100 border-rose-200',
        }
        return colors.get(status, 'text-slate-700 bg-slate-100 border-slate-200')

    @app.context_processor
    def inject_globals():
        return {
            'datetime': datetime,
            'timedelta': timedelta,
            'csrf_token': get_csrf_token,
            'pkt_now': pkt_now,
        }

    @app.cli.command('create-admin')
    @click.option('--username', prompt=True, help='Admin username')
    @click.option('--email', prompt=True, help='Admin email')
    @click.option('--password', prompt=True, hide_input=True, confirmation_prompt=True)
    @click.option('--role', default='super_admin', type=click.Choice(['admin', 'super_admin']))
    def create_admin_cmd(username, email, password, role):
        """Create an admin account interactively via Flask CLI."""
        ensure_schema()
        email = email.strip().lower()
        if Admin.query.filter(
            db.or_(Admin.username == username, Admin.email == email)
        ).first():
            click.echo('Error: An admin with that username or email already exists.')
            raise SystemExit(1)
        admin = Admin(
            username=username.strip(),
            email=email,
            password_hash=generate_password_hash(password),
            role=role,
        )
        db.session.add(admin)
        db.session.commit()
        click.echo(f'Created {role} account for {email}.')

    with app.app_context():
        ensure_schema()
        _INITIALIZED_URIS.add(app.config.get('SQLALCHEMY_DATABASE_URI'))
        seed_admin_from_env()

    return app
