from datetime import datetime, time, timedelta
import re

from flask import Blueprint, flash, jsonify, redirect, render_template, request, url_for
from flask_login import current_user, login_required
from werkzeug.security import check_password_hash, generate_password_hash

from app.config import (
    ACTIVE_STATUS_FLOW,
    ORDER_STATUSES,
    PAYMENT_METHODS,
    PICKUP_TIME_SLOTS,
    SERVICE_LEVELS,
    SERVICE_PRICES,
    SUPPORTED_CITIES,
)
from app.decorators import customer_required
from app.extensions import db
from app.models import Admin, Order, OrderStatusLog, Review
from app.utils import (
    FEATURED_REVIEWS,
    PHONE_RE,
    luhn_valid,
    pkt_now,
    to_pkt,
    utc_now,
)

main_bp = Blueprint('main', __name__)


@main_bp.route('/')
def home():
    db_reviews = Review.query.order_by(Review.created_at.desc()).limit(8).all()
    reviews = [
        {
            'name': rev.author.username,
            'city': rev.author.city,
            'service': rev.order.service_type.replace('_', ' ').title(),
            'rating': rev.rating,
            'comment': rev.comment,
            'verified': True,
        }
        for rev in db_reviews
    ]
    for item in FEATURED_REVIEWS:
        if len(reviews) >= 6:
            break
        reviews.append(item)

    avg_rating = round(sum(r['rating'] for r in reviews) / len(reviews), 1) if reviews else 5.0
    return render_template(
        'home.html',
        service_prices=SERVICE_PRICES,
        service_levels=SERVICE_LEVELS,
        supported_cities=SUPPORTED_CITIES,
        reviews=reviews,
        avg_rating=avg_rating,
    )


@main_bp.route('/dashboard')
@customer_required
def dashboard():
    recent_orders = (
        Order.query.filter_by(user_id=current_user.id)
        .order_by(Order.created_at.desc())
        .limit(4)
        .all()
    )
    all_orders = Order.query.filter_by(user_id=current_user.id).all()
    active_count = sum(
        1 for o in all_orders if o.status in ('scheduled', 'picked_up', 'in_progress', 'ready')
    )
    completed_count = sum(1 for o in all_orders if o.status == 'delivered')
    total_spent = sum(o.total_amount for o in all_orders if o.payment_status == 'paid')
    return render_template(
        'dashboard.html',
        recent_orders=recent_orders,
        active_count=active_count,
        completed_count=completed_count,
        total_orders_count=len(all_orders),
        total_spent=total_spent,
    )


@main_bp.route('/schedule-pickup', methods=['GET', 'POST'])
@customer_required
def schedule_pickup():
    today_pkt = pkt_now().date()
    min_date_obj = today_pkt + timedelta(days=1)
    max_date_obj = today_pkt + timedelta(days=30)
    min_date = min_date_obj.strftime('%Y-%m-%d')
    max_date = max_date_obj.strftime('%Y-%m-%d')

    if request.method == 'POST':
        service_type = request.form.get('service_type', '').strip()
        service_level = request.form.get('service_level', '').strip()
        pickup_date_raw = request.form.get('pickup_date', '').strip()
        pickup_time = request.form.get('pickup_time', '').strip()
        special_instructions = request.form.get('special_instructions', '').strip()
        payment_method = request.form.get('payment_method', '').strip()
        bags_raw = request.form.get('bags', '1').strip()

        errors = []
        if service_type not in SERVICE_PRICES:
            errors.append('Invalid service type selected.')
        if service_level not in SERVICE_LEVELS:
            errors.append('Invalid service level selected.')
        if pickup_time not in PICKUP_TIME_SLOTS:
            errors.append('Please select a valid pickup time slot.')
        if payment_method not in PAYMENT_METHODS:
            errors.append('Invalid payment method selected.')
        if len(special_instructions) > 500:
            errors.append('Special instructions cannot exceed 500 characters.')

        try:
            bags = int(bags_raw)
            if not (1 <= bags <= 10):
                errors.append('Number of bags must be between 1 and 10.')
        except ValueError:
            bags = 1
            errors.append('Number of bags must be a valid integer.')

        pickup_date = None
        try:
            parsed_date = datetime.strptime(pickup_date_raw, '%Y-%m-%d').date()
            if parsed_date < min_date_obj or parsed_date > max_date_obj:
                errors.append(f'Pickup date must be between {min_date} and {max_date}.')
            else:
                pickup_date = datetime.combine(parsed_date, time.min)
        except ValueError:
            errors.append('Please enter a valid pickup date (YYYY-MM-DD).')

        if errors:
            for err in errors:
                flash(err, 'error')
            return (
                render_template(
                    'schedule_pickup.html',
                    min_date=min_date,
                    max_date=max_date,
                    pickup_slots=PICKUP_TIME_SLOTS,
                    service_prices=SERVICE_PRICES,
                    service_levels=SERVICE_LEVELS,
                ),
                400,
            )

        unit_price = SERVICE_PRICES[service_type] + SERVICE_LEVELS[service_level]
        total_amount = unit_price * bags

        order = Order(
            user_id=current_user.id,
            service_type=service_type,
            service_level=service_level,
            bags=bags,
            pickup_date=pickup_date,
            pickup_time=pickup_time,
            special_instructions=special_instructions,
            total_amount=total_amount,
            payment_method=payment_method,
            payment_status='pending',
        )
        db.session.add(order)
        db.session.flush()

        db.session.add(
            OrderStatusLog(
                order_id=order.id,
                status='scheduled',
                changed_by=f'customer:{current_user.username}',
                note=f'Order placed ({bags} bag{"s" if bags > 1 else ""}, {payment_method.upper()})',
            )
        )
        db.session.commit()

        if payment_method == 'card':
            flash('Order created! Complete card payment below to confirm.', 'info')
            return redirect(url_for('main.checkout', order_id=order.id))

        flash('Pickup scheduled successfully!', 'success')
        return redirect(url_for('main.track_order', order_id=order.id))

    return render_template(
        'schedule_pickup.html',
        min_date=min_date,
        max_date=max_date,
        pickup_slots=PICKUP_TIME_SLOTS,
        service_prices=SERVICE_PRICES,
        service_levels=SERVICE_LEVELS,
    )


@main_bp.route('/checkout/<int:order_id>', methods=['GET', 'POST'])
@customer_required
def checkout(order_id):
    order = Order.query.filter_by(id=order_id, user_id=current_user.id).first_or_404()

    if order.status == 'cancelled':
        flash('Cancelled orders cannot be paid.', 'error')
        return redirect(url_for('main.track_order', order_id=order.id))

    if order.payment_status == 'paid':
        flash('This order is already paid.', 'info')
        return redirect(url_for('main.track_order', order_id=order.id))

    if request.method == 'POST':
        cardholder = request.form.get('cardholder_name', '').strip()
        card_number = re.sub(r'[\s-]+', '', request.form.get('card_number', ''))
        expiry = request.form.get('expiry', '').strip()
        cvv = request.form.get('cvv', '').strip()

        errors = []
        if len(cardholder) < 2 or len(cardholder) > 80:
            errors.append('Please enter the cardholder name.')
        if not luhn_valid(card_number):
            errors.append('Invalid card number. Please check the digits and try again.')

        exp_match = re.match(r'^(0[1-9]|1[0-2])\/(\d{2})$', expiry)
        if not exp_match:
            errors.append('Expiry date must be in MM/YY format.')
        else:
            exp_month = int(exp_match.group(1))
            exp_year = 2000 + int(exp_match.group(2))
            now_pkt = pkt_now()
            if (exp_year, exp_month) < (now_pkt.year, now_pkt.month):
                errors.append('This card has expired.')

        if not (cvv.isdigit() and len(cvv) in (3, 4)):
            errors.append('CVV must be 3 or 4 digits.')

        if errors:
            for err in errors:
                flash(err, 'error')
            return render_template('checkout.html', order=order), 400

        order.payment_method = 'card'
        order.payment_status = 'paid'
        order.updated_at = utc_now()
        last4 = card_number[-4:]
        db.session.add(
            OrderStatusLog(
                order_id=order.id,
                status=order.status,
                changed_by=f'customer:{current_user.username}',
                note=f'Card payment completed (•••• {last4})',
            )
        )
        db.session.commit()
        flash(f'Payment of PKR {order.total_amount:,.0f} confirmed! Pickup is scheduled.', 'success')
        return redirect(url_for('main.track_order', order_id=order.id))

    return render_template('checkout.html', order=order)


@main_bp.route('/track-order/<int:order_id>')
@customer_required
def track_order(order_id):
    order = Order.query.filter_by(id=order_id, user_id=current_user.id).first_or_404()
    return render_template(
        'track_order.html',
        order=order,
        active_statuses=ACTIVE_STATUS_FLOW,
    )


@main_bp.route('/order/<int:order_id>/cancel', methods=['POST'])
@customer_required
def cancel_order(order_id):
    order = Order.query.filter_by(id=order_id, user_id=current_user.id).first_or_404()
    if order.status != 'scheduled':
        flash('Only scheduled orders that have not been picked up can be cancelled.', 'error')
        return redirect(url_for('main.track_order', order_id=order.id)), 400

    order.status = 'cancelled'
    order.updated_at = utc_now()
    db.session.add(
        OrderStatusLog(
            order_id=order.id,
            status='cancelled',
            changed_by=f'customer:{current_user.username}',
            note='Cancelled by customer prior to pickup',
        )
    )
    db.session.commit()
    flash(f'Order #{order.id} has been cancelled.', 'info')
    return redirect(url_for('main.track_order', order_id=order.id))


@main_bp.route('/order/<int:order_id>/review', methods=['POST'])
@customer_required
def submit_review(order_id):
    order = Order.query.filter_by(id=order_id, user_id=current_user.id).first_or_404()
    if order.status != 'delivered':
        flash('You can review an order once it has been delivered.', 'error')
        return redirect(url_for('main.track_order', order_id=order.id)), 400
    if order.review:
        flash('You have already submitted a review for this order.', 'info')
        return redirect(url_for('main.track_order', order_id=order.id)), 400

    rating_raw = request.form.get('rating', '').strip()
    comment = request.form.get('comment', '').strip()

    try:
        rating = int(rating_raw)
    except ValueError:
        rating = 0

    if not (1 <= rating <= 5):
        flash('Please select a star rating between 1 and 5.', 'error')
        return redirect(url_for('main.track_order', order_id=order.id)), 400
    if not (5 <= len(comment) <= 300):
        flash('Review comment must be between 5 and 300 characters.', 'error')
        return redirect(url_for('main.track_order', order_id=order.id)), 400

    review = Review(
        user_id=current_user.id,
        order_id=order.id,
        rating=rating,
        comment=comment,
    )
    db.session.add(review)
    db.session.commit()
    flash('Thank you for your review! It is now featured on LaundryPak.', 'success')
    return redirect(url_for('main.track_order', order_id=order.id))


@main_bp.route('/order-history')
@customer_required
def order_history():
    status_filter = request.args.get('status', '').strip()
    query = Order.query.filter_by(user_id=current_user.id)
    if status_filter in ORDER_STATUSES:
        query = query.filter_by(status=status_filter)
    orders = query.order_by(Order.created_at.desc()).all()
    return render_template(
        'order_history.html',
        orders=orders,
        status_filter=status_filter,
        order_statuses=ORDER_STATUSES,
    )


@main_bp.route('/account')
@customer_required
def account():
    return render_template('account.html', cities=SUPPORTED_CITIES)


@main_bp.route('/update-account', methods=['POST'])
@customer_required
def update_account():
    phone = request.form.get('phone', '').strip()
    address = request.form.get('address', '').strip()
    city = request.form.get('city', '').strip()

    errors = []
    if not PHONE_RE.match(phone):
        errors.append('Please enter a valid phone number.')
    if len(address) < 5 or len(address) > 500:
        errors.append('Address must be between 5 and 500 characters.')
    if city not in SUPPORTED_CITIES:
        errors.append('Please select a supported city.')

    if errors:
        for err in errors:
            flash(err, 'error')
        return redirect(url_for('main.account')), 400

    current_user.phone = phone
    current_user.address = address
    current_user.city = city
    db.session.commit()

    flash('Account updated successfully!', 'success')
    return redirect(url_for('main.account'))


@main_bp.route('/change-password', methods=['POST'])
@customer_required
def change_password():
    current_password = request.form.get('current_password', '')
    new_password = request.form.get('new_password', '')
    confirm_password = request.form.get('confirm_password', '')

    if not check_password_hash(current_user.password_hash, current_password):
        flash('Current password is incorrect.', 'error')
        return redirect(url_for('main.account')), 400
    if len(new_password) < 6:
        flash('New password must be at least 6 characters long.', 'error')
        return redirect(url_for('main.account')), 400
    if new_password != confirm_password:
        flash('New passwords do not match.', 'error')
        return redirect(url_for('main.account')), 400

    current_user.password_hash = generate_password_hash(new_password)
    db.session.commit()
    flash('Password updated successfully!', 'success')
    return redirect(url_for('main.account'))


@main_bp.route('/api/order-status/<int:order_id>')
@login_required
def get_order_status(order_id):
    if isinstance(current_user, Admin):
        order = db.session.get(Order, order_id)
        if not order:
            return jsonify({'success': False, 'error': 'Order not found'}), 404
    else:
        order = Order.query.filter_by(id=order_id, user_id=current_user.id).first()
        if not order:
            return jsonify({'success': False, 'error': 'Order not found'}), 404

    created_pkt = to_pkt(order.created_at)
    updated_pkt = to_pkt(order.updated_at or order.created_at)
    status_index = (
        ACTIVE_STATUS_FLOW.index(order.status)
        if order.status in ACTIVE_STATUS_FLOW
        else -1
    )

    return jsonify(
        {
            'success': True,
            'order_id': order.id,
            'status': order.status,
            'status_label': order.status.replace('_', ' ').title(),
            'status_index': status_index,
            'payment_status': order.payment_status,
            'payment_method': order.payment_method,
            'created_at': created_pkt.strftime('%Y-%m-%d %H:%M PKT'),
            'updated_at': updated_pkt.strftime('%b %d, %Y at %I:%M %p PKT'),
            'pickup_date': order.pickup_date.strftime('%Y-%m-%d'),
            'pickup_time': order.pickup_time,
            'logs': [
                {
                    'status': log.status,
                    'status_label': log.status.replace('_', ' ').title(),
                    'changed_by': log.changed_by,
                    'note': log.note or '',
                    'timestamp': to_pkt(log.created_at).strftime('%b %d, %Y at %I:%M %p'),
                }
                for log in order.status_logs
            ],
        }
    )
