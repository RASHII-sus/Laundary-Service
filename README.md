# LaundryPak — Laundry Pickup, Tracking & Operations Platform

A full-stack laundry service web application built with a modular **Flask Application Factory** architecture, designed for doorstep pickup scheduling, live order tracking, simulated 3D card checkout, verified customer reviews, and an analytics-driven admin portal.

---

## Key Features

### Customer Experience
- **Authentication & Security:** Registration and login with server-side validation, password hashing (`Werkzeug`), CSRF protection on all state-changing routes, and login rate limiting.
- **Interactive Pickup Scheduling:** Service selection (`Wash & Fold`, `Wash & Iron`, `Dry Cleaning`), Standard (48h) vs. Express (24h) turnaround, 1–10 bag quantity stepper, live PKR pricing calculator, and 2-hour PKT pickup windows.
- **Simulated 3D Card Checkout & COD:** Cash on Delivery (COD) or interactive 3D flipping card checkout with Luhn, expiry, and CVV validation.
- **Live Order Tracking & Cancellation:** Animated 5-stage progress stepper (`Scheduled` → `Picked Up` → `In Progress` → `Ready` → `Delivered`), live AJAX status updates without full page reloads, auto-polling toggle, activity audit timeline, and self-service cancellation prior to pickup.
- **Verified Customer Reviews:** Delivered orders can be rated (1–5 stars) and reviewed; reviews appear in the homepage horizontal sliding showcase row.
- **Account Management:** Profile updates (city, phone, address) and verified password changes.

### Admin & Operations Panel
- **Role-Based Access Control (RBAC):** Dedicated `/admin` portal separated from customer accounts, supporting `admin` and `super_admin` roles.
- **Live Operations Dashboard:** PKT-accurate KPI cards with live JSON stats refresh, order status distribution chart (Chart.js), and service revenue breakdown.
- **Order & Customer Management:** Paginated, searchable, and filterable order/customer views, inline status quick-updates, admin notes, and full audit timelines.
- **Computed Analytics:** 30-day PKT daily revenue chart, service & city performance, payment method breakdown, revenue growth rate, customer retention rate, and average fulfillment time.
- **Staff Management:** `super_admin` accounts can provision additional admin staff from Admin Settings.

### UI/UX & 2D/3D Animations
- 3D perspective tilt cards with cursor-tracked specular highlights (`data-tilt-3d`).
- Pure CSS 3D floating washer hero illustration with rotating drum and rising bubbles.
- Interactive 3D flipping payment card (`rotateY(180deg)` on CVV focus).
- Side-in scroll-reveal transitions (`.slide-in-left`, `.slide-in-right`, `.reveal`) and continuous pause-on-hover horizontal review marquee.
- Category-aware animated flash toasts, responsive mobile navigation/sidebar drawers, and full `prefers-reduced-motion` accessibility support.

---

## Project Root Architecture

```text
Laundary-Service/
├── app/
│   ├── __init__.py            # Application factory (create_app), CSRF, filters, CLI commands
│   ├── config.py              # Environment configs (Development, Testing, Production) & domain constants
│   ├── extensions.py          # SQLAlchemy & Flask-Login extension instances
│   ├── models.py              # User, Admin, Order, OrderStatusLog, Review models
│   ├── decorators.py          # @admin_required and @customer_required guards
│   ├── utils.py               # PKT/UTC helpers, Luhn check, rate limiter, schema check
│   ├── routes/
│   │   ├── __init__.py        # Blueprint exports
│   │   ├── auth.py            # /register, /login, /logout
│   │   ├── main.py            # Customer dashboard, booking, checkout, tracking, reviews, /api/*
│   │   └── admin.py           # /admin/* portal, analytics, settings, /admin/api/*
│   ├── static/
│   │   ├── css/animations.css # 2D/3D keyframes, transitions, marquee, reduced-motion rules
│   │   └── js/ui.js           # Scroll reveal, 3D tilt controller, toasts, drawers
│   └── templates/
│       ├── base.html          # Customer base layout
│       ├── home.html          # Landing page + sliding customer reviews row
│       ├── login.html / register.html
│       ├── dashboard.html / schedule_pickup.html / checkout.html
│       ├── track_order.html / order_history.html / account.html
│       ├── 404.html / error_csrf.html
│       └── admin/             # Admin base, login, dashboard, orders, customers, analytics, settings
├── tests/
│   ├── __init__.py
│   └── test_app.py            # Automated unittest suite
├── run.py                     # WSGI / development entry point (`app = create_app()`)
├── requirements.txt           # Python dependencies
├── .env.example               # Environment variable template (no real secrets)
├── .gitignore                 # Excludes .env, local SQLite DBs, instance/, __pycache__/
└── README.md
```

---

## Technology Stack

| Layer | Technologies |
| :--- | :--- |
| **Backend** | Python 3.10+, Flask 2.3, Flask-Login 0.6, Werkzeug 2.3 |
| **ORM & Database** | Flask-SQLAlchemy 3.0, SQLite (default) / PostgreSQL-ready via `DATABASE_URL` |
| **Frontend** | Jinja2, Tailwind CSS, Vanilla ES6 JavaScript, CSS3 2D/3D Transforms |
| **Visualizations & Icons** | Chart.js, Font Awesome 6 Free, Plus Jakarta Sans |
| **Testing** | Python `unittest` + Flask test client |

---

## Getting Started

### 1. Clone & Create Virtual Environment
```bash
git clone https://github.com/RASHII-sus/Laundary-Service.git
cd Laundary-Service
python -m venv .venv
# Windows:
.venv\Scripts\activate
# macOS/Linux:
source .venv/bin/activate
```

### 2. Install Dependencies
```bash
pip install -r requirements.txt
```

### 3. Configure Environment Variables
Copy `.env.example` to `.env` (never commit `.env` or secrets to Git):
```bash
cp .env.example .env
```
Set a strong random `SECRET_KEY` and, for production, point `DATABASE_URL` to your PostgreSQL or managed database.

### 4. Create an Admin Account
Use the built-in Flask CLI command (no hardcoded credentials exist in source code):
```bash
flask --app run create-admin
```
*(Alternatively, set `ADMIN_USERNAME`, `ADMIN_EMAIL`, and `ADMIN_PASSWORD` in your environment before startup.)*

### 5. Run the Application
```bash
python run.py
```
Open `http://127.0.0.1:5000` in your browser. For production WSGI serving:
```bash
gunicorn run:app
```

---

## Running Automated Tests

```bash
python -m unittest discover -s tests -v
```

The test suite runs against an isolated temporary SQLite database and covers CSRF enforcement, login rate limiting, input validation, role/resource authorization, multi-bag pickup booking, Luhn card checkout, order cancellation, live status APIs, PKT analytics/stats, customer reviews, and admin RBAC settings.

---

## Security Practices

- **No committed secrets or databases:** `.env`, `instance/`, `*.db`, and private keys are excluded via `.gitignore`.
- **CSRF protection:** Every state-changing form and JSON API endpoint enforces session CSRF tokens.
- **Session hardening:** `HttpOnly` and `SameSite=Lax` cookies enabled by default (`Secure` configurable for HTTPS in production).
- **Least privilege:** Separate `User` and `Admin` authentication loaders and route decorators.
