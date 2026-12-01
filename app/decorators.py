from functools import wraps

from flask import flash, jsonify, redirect, request, url_for
from flask_login import current_user

from app.extensions import login_manager
from app.models import Admin


def admin_required(f):
    @wraps(f)
    def decorated_function(*args, **kwargs):
        if not current_user.is_authenticated or not isinstance(current_user, Admin):
            if request.path.startswith('/admin/api/'):
                return jsonify({'success': False, 'error': 'Admin access required'}), 403
            flash('Admin access required!', 'error')
            return redirect(url_for('admin.login'))
        return f(*args, **kwargs)

    return decorated_function


def customer_required(f):
    @wraps(f)
    def decorated_function(*args, **kwargs):
        if not current_user.is_authenticated:
            return login_manager.unauthorized()
        if isinstance(current_user, Admin):
            if request.path.startswith('/api/'):
                return jsonify({'success': False, 'error': 'Customer account required'}), 403
            flash('Please use the admin panel for administrative tasks.', 'info')
            return redirect(url_for('admin.dashboard'))
        return f(*args, **kwargs)

    return decorated_function
