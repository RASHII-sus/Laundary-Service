from datetime import timedelta

from flask import Blueprint, flash, jsonify, redirect, render_template, request, url_for
from flask_login import current_user, login_user, logout_user
from sqlalchemy import func
from werkzeug.security import check_password_hash, generate_password_hash

from app.config import ORDER_STATUSES, PAYMENT_STATUSES
from app.decorators import admin_required
from app.extensions import db
from app.models import Admin, Order, OrderStatusLog, User
from app.utils import (
    EMAIL_RE,
    clear_failed_logins,
    is_rate_limited,
    pkt_now,
    pkt_today_bounds_utc,
    record_failed_login,
    to_pkt,
    utc_now,
)

admin_bp = Blueprint('admin', __name__, url_prefix='/admin')


@admin_bp.route('/login', methods=['GET', 'POST'])
def login():
    if current_user.is_authenticated and isinstance(current_user, Admin):
        return redirect(url_for('admin.dashboard'))

    if request.method == 'POST':
        if is_rate_limited('admin_login'):
            flash('Too many failed admin login attempts. Please wait a few minutes.', 'error')
            return render_template('admin/login.html'), 429

        email = request.form.get('email', '').strip().lower()
        password = request.form.get('password', '')

        if not email or not password:
            flash('Email and password are required.', 'error')
            return render_template('admin/login.html'), 400

        admin = Admin.query.filter_by(email=email).first()
        if admin and check_password_hash(admin.password_hash, password):
            clear_failed_logins('admin_login')
            admin.last_login = utc_now()
            db.session.commit()
            login_user(admin)
            return redirect(url_for('admin.dashboard'))

        record_failed_login('admin_login')
        flash('Invalid admin credentials!', 'error')
        return render_template('admin/login.html'), 401

    return render_template('admin/login.html')


@admin_bp.route('/logout', methods=['POST'])
@admin_required
def logout():
    logout_user()
    flash('Signed out of admin panel.', 'info')
    return redirect(url_for('main.home'))


@admin_bp.route('/dashboard')
@admin_required
def dashboard():
    start_utc, end_utc = pkt_today_bounds_utc()

    total_orders = Order.query.count()
    total_customers = User.query.count()
    pending_orders = Order.query.filter_by(status='scheduled').count()
    revenue_today = (
        db.session.query(func.sum(Order.total_amount))
        .filter(
            Order.created_at >= start_utc,
            Order.created_at < end_utc,
            Order.payment_status == 'paid',
        )
        .scalar()
        or 0
    )

    recent_orders = Order.query.order_by(Order.created_at.desc()).limit(10).all()

    status_counts = {
        status: Order.query.filter_by(status=status).count()
        for status in ORDER_STATUSES
    }

    service_revenue = (
        db.session.query(
            Order.service_type,
            func.sum(Order.total_amount),
            func.count(Order.id),
        )
        .filter(Order.payment_status == 'paid')
        .group_by(Order.service_type)
        .all()
    )

    return render_template(
        'admin/dashboard.html',
        total_orders=total_orders,
        total_customers=total_customers,
        pending_orders=pending_orders,
        revenue_today=revenue_today,
        recent_orders=recent_orders,
        status_counts=status_counts,
        service_revenue=service_revenue,
    )


@admin_bp.route('/orders')
@admin_required
def orders():
    page = max(1, request.args.get('page', 1, type=int))
    status_filter = request.args.get('status', '').strip()
    search = request.args.get('search', '').strip()

    query = Order.query

    if status_filter in ORDER_STATUSES:
        query = query.filter_by(status=status_filter)
    else:
        status_filter = ''

    if search:
        conditions = [
            User.username.contains(search),
            User.email.contains(search),
        ]
        if search.isdigit():
            conditions.append(Order.id == int(search))
        query = query.join(User).filter(db.or_(*conditions))

    paginated_orders = query.order_by(Order.created_at.desc()).paginate(
        page=page, per_page=20, error_out=False
    )

    return render_template(
        'admin/orders.html',
        orders=paginated_orders,
        status_filter=status_filter,
        search=search,
        order_statuses=ORDER_STATUSES,
    )


@admin_bp.route('/order/<int:order_id>')
@admin_required
def order_detail(order_id):
    order = db.session.get(Order, order_id)
    if not order:
        return render_template('404.html'), 404
    return render_template(
        'admin/order_detail.html',
        order=order,
        order_statuses=ORDER_STATUSES,
        payment_statuses=PAYMENT_STATUSES,
    )


@admin_bp.route('/order/<int:order_id>/update', methods=['POST'])
@admin_required
def update_order(order_id):
    order = db.session.get(Order, order_id)
    if not order:
        flash('Order not found.', 'error')
        return redirect(url_for('admin.orders')), 404

    new_status = request.form.get('status', '').strip()
    new_payment_status = request.form.get('payment_status', '').strip()
    admin_notes = request.form.get('admin_notes', '').strip()

    if new_status not in ORDER_STATUSES:
        flash('Invalid order status selected.', 'error')
        return redirect(url_for('admin.order_detail', order_id=order.id)), 400
    if new_payment_status not in PAYMENT_STATUSES:
        flash('Invalid payment status selected.', 'error')
        return redirect(url_for('admin.order_detail', order_id=order.id)), 400
    if len(admin_notes) > 1000:
        flash('Admin notes cannot exceed 1000 characters.', 'error')
        return redirect(url_for('admin.order_detail', order_id=order.id)), 400

    changed_parts = []
    if order.status != new_status:
        changed_parts.append(f'status: {order.status} → {new_status}')
    if order.payment_status != new_payment_status:
        changed_parts.append(f'payment: {order.payment_status} → {new_payment_status}')

    order.status = new_status
    order.payment_status = new_payment_status
    order.admin_notes = admin_notes
    order.updated_at = utc_now()

    if changed_parts:
        db.session.add(
            OrderStatusLog(
                order_id=order.id,
                status=new_status,
                changed_by=f'admin:{current_user.username}',
                note=', '.join(changed_parts),
            )
        )

    db.session.commit()
    flash(f'Order #{order.id} updated successfully!', 'success')
    return redirect(url_for('admin.order_detail', order_id=order.id))


@admin_bp.route('/customers')
@admin_required
def customers():
    page = max(1, request.args.get('page', 1, type=int))
    search = request.args.get('search', '').strip()

    query = User.query
    if search:
        query = query.filter(
            db.or_(
                User.username.contains(search),
                User.email.contains(search),
                User.phone.contains(search),
            )
        )

    paginated_customers = query.order_by(User.created_at.desc()).paginate(
        page=page, per_page=20, error_out=False
    )
    return render_template('admin/customers.html', customers=paginated_customers, search=search)


@admin_bp.route('/customer/<int:customer_id>')
@admin_required
def customer_detail(customer_id):
    customer = db.session.get(User, customer_id)
    if not customer:
        return render_template('404.html'), 404
    customer_orders = (
        Order.query.filter_by(user_id=customer_id)
        .order_by(Order.created_at.desc())
        .all()
    )
    total_spent = sum(
        order.total_amount for order in customer_orders if order.payment_status == 'paid'
    )
    total_orders = len(customer_orders)

    return render_template(
        'admin/customer_detail.html',
        customer=customer,
        orders=customer_orders,
        total_spent=total_spent,
        total_orders=total_orders,
    )


@admin_bp.route('/analytics')
@admin_required
def analytics():
    now_utc = utc_now()
    cutoff_30 = now_utc - timedelta(days=30)
    cutoff_60 = now_utc - timedelta(days=60)

    recent_paid_orders = (
        Order.query.filter(
            Order.created_at >= cutoff_30,
            Order.payment_status == 'paid',
        )
        .order_by(Order.created_at.asc())
        .all()
    )
    daily_map = {}
    for order in recent_paid_orders:
        pkt_date = to_pkt(order.created_at).date()
        entry = daily_map.setdefault(pkt_date, {'revenue': 0.0, 'orders': 0})
        entry['revenue'] += float(order.total_amount)
        entry['orders'] += 1

    daily_revenue = [
        {
            'label': d.strftime('%m/%d'),
            'iso': d.strftime('%Y-%m-%d'),
            'revenue': info['revenue'],
            'orders': info['orders'],
        }
        for d, info in sorted(daily_map.items())
    ]

    service_stats = (
        db.session.query(
            Order.service_type,
            func.count(Order.id).label('count'),
            func.sum(Order.total_amount).label('revenue'),
        )
        .filter(Order.payment_status == 'paid')
        .group_by(Order.service_type)
        .all()
    )

    city_stats = (
        db.session.query(
            User.city,
            func.count(Order.id).label('orders'),
            func.sum(Order.total_amount).label('revenue'),
        )
        .join(Order)
        .filter(Order.payment_status == 'paid')
        .group_by(User.city)
        .all()
    )

    rev_current_30 = sum(o.total_amount for o in recent_paid_orders)
    rev_prev_30 = (
        db.session.query(func.sum(Order.total_amount))
        .filter(
            Order.created_at >= cutoff_60,
            Order.created_at < cutoff_30,
            Order.payment_status == 'paid',
        )
        .scalar()
        or 0
    )
    if rev_prev_30 > 0:
        growth_rate = round(((rev_current_30 - rev_prev_30) / rev_prev_30) * 100, 1)
    else:
        growth_rate = None

    order_counts_per_user = (
        db.session.query(Order.user_id, func.count(Order.id))
        .group_by(Order.user_id)
        .all()
    )
    customers_with_orders = len(order_counts_per_user)
    repeat_customers = sum(1 for _, cnt in order_counts_per_user if cnt >= 2)
    retention_rate = (
        round((repeat_customers / customers_with_orders) * 100, 1)
        if customers_with_orders > 0
        else 0.0
    )

    delivered_orders = Order.query.filter_by(status='delivered').all()
    if delivered_orders:
        avg_seconds = sum(
            max(0.0, ((o.updated_at or o.created_at) - o.created_at).total_seconds())
            for o in delivered_orders
        ) / len(delivered_orders)
        avg_processing_days = round(avg_seconds / 86400.0, 1)
    else:
        avg_processing_days = None

    payment_stats = (
        db.session.query(
            Order.payment_method,
            func.count(Order.id),
            func.sum(Order.total_amount),
        )
        .group_by(Order.payment_method)
        .all()
    )

    return render_template(
        'admin/analytics.html',
        daily_revenue=daily_revenue,
        service_stats=service_stats,
        city_stats=city_stats,
        payment_stats=payment_stats,
        growth_rate=growth_rate,
        retention_rate=retention_rate,
        avg_processing_days=avg_processing_days,
        total_paid_revenue=rev_current_30,
    )


@admin_bp.route('/settings', methods=['GET', 'POST'])
@admin_required
def settings():
    if request.method == 'POST':
        action = request.form.get('action', 'update_profile')

        if action == 'create_admin':
            if current_user.role != 'super_admin':
                flash('Only super admins can create new admin accounts.', 'error')
                return redirect(url_for('admin.settings')), 403

            new_username = request.form.get('staff_username', '').strip()
            new_email = request.form.get('staff_email', '').strip().lower()
            new_pw = request.form.get('staff_password', '')
            new_role = request.form.get('staff_role', 'admin').strip()

            if not (3 <= len(new_username) <= 80):
                flash('Staff username must be 3–80 characters.', 'error')
                return redirect(url_for('admin.settings')), 400
            if not EMAIL_RE.match(new_email):
                flash('Valid staff email is required.', 'error')
                return redirect(url_for('admin.settings')), 400
            if len(new_pw) < 8:
                flash('Staff password must be at least 8 characters.', 'error')
                return redirect(url_for('admin.settings')), 400
            if new_role not in ('admin', 'super_admin'):
                flash('Invalid admin role.', 'error')
                return redirect(url_for('admin.settings')), 400
            if Admin.query.filter(
                db.or_(Admin.username == new_username, Admin.email == new_email)
            ).first():
                flash('An admin with that username or email already exists.', 'error')
                return redirect(url_for('admin.settings')), 400

            staff = Admin(
                username=new_username,
                email=new_email,
                password_hash=generate_password_hash(new_pw),
                role=new_role,
            )
            db.session.add(staff)
            db.session.commit()
            flash(f'Admin account "{new_username}" created.', 'success')
            return redirect(url_for('admin.settings'))

        username = request.form.get('username', '').strip()
        email = request.form.get('email', '').strip().lower()
        current_password = request.form.get('current_password', '')
        new_password = request.form.get('new_password', '')

        if not (3 <= len(username) <= 80):
            flash('Username must be 3–80 characters.', 'error')
            return redirect(url_for('admin.settings')), 400
        if not EMAIL_RE.match(email):
            flash('Please enter a valid email address.', 'error')
            return redirect(url_for('admin.settings')), 400

        if Admin.query.filter(Admin.username == username, Admin.id != current_user.id).first():
            flash('That username is already in use by another admin.', 'error')
            return redirect(url_for('admin.settings')), 400
        if Admin.query.filter(Admin.email == email, Admin.id != current_user.id).first():
            flash('That email is already in use by another admin.', 'error')
            return redirect(url_for('admin.settings')), 400

        if new_password:
            if not check_password_hash(current_user.password_hash, current_password):
                flash('Current password is required and must be correct to set a new password.', 'error')
                return redirect(url_for('admin.settings')), 400
            if len(new_password) < 8:
                flash('New admin password must be at least 8 characters.', 'error')
                return redirect(url_for('admin.settings')), 400
            current_user.password_hash = generate_password_hash(new_password)

        current_user.username = username
        current_user.email = email
        db.session.commit()
        flash('Settings updated successfully!', 'success')

    admins = Admin.query.order_by(Admin.created_at.asc()).all()
    return render_template('admin/settings.html', admins=admins)


@admin_bp.route('/api/quick-update', methods=['POST'])
@admin_required
def quick_update():
    if not request.is_json:
        return jsonify({'success': False, 'error': 'JSON payload required'}), 400

    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return jsonify({'success': False, 'error': 'Invalid JSON payload'}), 400

    order_id = data.get('order_id')
    new_status = data.get('status')

    try:
        order_id = int(order_id)
    except (TypeError, ValueError):
        return jsonify({'success': False, 'error': 'Valid integer order_id is required'}), 400

    if new_status not in ORDER_STATUSES:
        return jsonify({'success': False, 'error': 'Invalid order status'}), 400

    order = db.session.get(Order, order_id)
    if not order:
        return jsonify({'success': False, 'error': f'Order #{order_id} not found'}), 404

    old_status = order.status
    order.status = new_status
    order.updated_at = utc_now()

    if old_status != new_status:
        db.session.add(
            OrderStatusLog(
                order_id=order.id,
                status=new_status,
                changed_by=f'admin:{current_user.username}',
                note=f'Quick update: {old_status} → {new_status}',
            )
        )

    db.session.commit()
    return jsonify(
        {
            'success': True,
            'order_id': order.id,
            'status': order.status,
            'message': f'Order #{order.id} status updated to {new_status.replace("_", " ").title()}',
        }
    )


@admin_bp.route('/api/dashboard-stats')
@admin_required
def dashboard_stats():
    start_utc, end_utc = pkt_today_bounds_utc()

    return jsonify(
        {
            'success': True,
            'total_orders': Order.query.count(),
            'total_customers': User.query.count(),
            'orders_today': Order.query.filter(
                Order.created_at >= start_utc, Order.created_at < end_utc
            ).count(),
            'revenue_today': float(
                db.session.query(func.sum(Order.total_amount))
                .filter(
                    Order.created_at >= start_utc,
                    Order.created_at < end_utc,
                    Order.payment_status == 'paid',
                )
                .scalar()
                or 0
            ),
            'pending_orders': Order.query.filter_by(status='scheduled').count(),
            'in_progress': Order.query.filter_by(status='in_progress').count(),
            'refreshed_at': pkt_now().strftime('%I:%M:%S %p PKT'),
        }
    )
