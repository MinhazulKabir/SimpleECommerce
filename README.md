# AuroraStore (SimpleECommerce)

A production-ready Django e-commerce storefront and custom admin operations panel featuring live AJAX cart updates, multi-size product variants, promotional coupons, Inside/Outside Dhaka courier zone billing, saved delivery address books, verified-buyer product reviews, PDF invoice generation, and 7-day auto-purging error logging.

---

## Features

### Liquid Glass interface

The storefront, account pages, error screens and operations panel share the theme in `panel/static/panel/css/admin.css`. DM Sans is served locally with its OFL license. Uploaded photos take priority over the demo product illustrations in `store/static/store/products/`. The `product_art` template filter selects the illustration or a generic bag when a product has no photo.

### Customer Storefront (`/`)
- **Catalog & Merchandising**: Searchable and sortable product catalog with a swipeable **Special Discount** carousel and stock/discount filters (`All Products`, `In Stock Only`, `Stock Out`, `Stock Out Soon`, `Special Discount`). Featured sorts by review count. Choose Newest for recent additions or sort by the discounted price.
- **Product Detail & Reviews**: Rich formatted product specifications (HTML-sanitized), variant/size selector chips, stock status badges, and verified-buyer-only star ratings and comments.
- **Live AJAX Cart & Slide-Over Drawer**: Session-backed cart supporting separate line items per size/option, inline quantity steppers, stock clamping, and live subtotal updates.
- **Wishlist & Saved Addresses**: One-click wishlist toggling and a multi-address book (`Home`, `Office`, `Permanent`, etc.) with Inside/Outside Dhaka courier zone pricing.
- **Checkout & PDF Invoices**: Coupon validation (percentage or fixed discount with caps, date windows, and usage limits), atomic stock deduction, printable HTML order receipts, and ReportLab A4 PDF invoice downloads (`/orders/<id>/pdf/`).

### Custom Admin Panel (`/panel/`)
*Note: Django's default `/admin/` is replaced and redirects to the custom `/panel/` dashboard.*
- **Executive Dashboard**: Paid revenue, active pipeline, order status breakdown, user role summary, unsold inventory valuation, low-stock alerts, and recently sold items.
- **Full CRUD Management**:
  - **Orders**: Multi-item inline order builder, quick status & payment updates, and PDF/print receipts.
  - **Products & Categories**: Image uploads with automatic orphan file cleanup on replace/clear/delete, rich-text editor, stock-level filtering (`available`, `low`, `out`), DataTable sorting, and CSV export.
  - **Customers**: Customer directory with lifetime spend metrics, order history, and safe deletion (cascading associated orders/addresses and cleaning up linked customer login accounts without touching staff/admin users).
  - **Coupons & Courier Charges**: Dynamic promotional codes and configurable Inside/Outside Dhaka delivery fees.
  - **Users & Roles** *(Administrator only)*: Staff/Manager/Admin management with self-deletion protection.

### Automatic 7-Day Error Logging (`logs/error.log`)
- Configured via `config.logging_handlers.SevenDayPurgingFileHandler` and `config.middleware.UserErrorLoggingMiddleware`.
- Automatically captures unhandled exceptions (`500` with full tracebacks), HTTP `4xx`/`5xx` responses, Django security/request/database errors, and user-facing `messages.error` alerts (including request method, URL path, user identity, and client IP).
- Tracks each 7-day log cycle reliably across restarts and multiple Gunicorn workers; once **7 days** have elapsed, the old log file is automatically deleted and a fresh `logs/error.log` is created.
- Custom standalone error pages (`400.html`, `403.html`, `404.html`, `500.html`) ensure clean user feedback when `DJANGO_DEBUG=False`.

---

## Tech Stack

- **Backend**: Python 3, Django `6.1.4`
- **Database**: SQLite (configured with connection timeout for concurrency) or PostgreSQL via environment variables
- **PDF & Media**: ReportLab `5.1.3`, Pillow `13.0.0`
- **Production Serving**: Gunicorn `27.0.1`, WhiteNoise `6.12.0`

---

## Project Structure

```text
SimpleECommerce/
├── accounts/           # Custom email-based User model, login, registration, logout
├── config/             # Settings, URLs, WSGI/ASGI, 7-day log handler, error middleware
├── logs/               # Runtime error log directory (auto-purged every 7 days)
├── media/              # Uploaded product images
├── panel/              # Custom staff/admin control panel, mixins, static assets, templates
├── store/              # Storefront views, cart, checkout services, PDF generator, models
├── templates/          # Custom 400, 403, 404, 500 error templates
├── .env.example        # Environment variable template for live deployment
├── manage.py           # Django CLI (auto-delegates to .venv if present)
├── Procfile            # Process file for Gunicorn deployments
└── requirements.txt    # Python dependencies
```

---

## Local Setup

1. **Create and activate a virtual environment**
   ```bash
   python3 -m venv .venv
   source .venv/bin/activate
   ```

2. **Install dependencies**
   ```bash
   python -m pip install -r requirements.txt
   ```

3. **Apply database migrations**
   ```bash
   python manage.py migrate
   ```

4. **Seed sample catalog, customers, orders, and accounts** *(optional for development)*
   ```bash
   python manage.py seed_db
   ```
   Seeded credentials:
   - **Administrator**: `admin@admin.com` / `admin@admin.com`
   - **Manager**: `manager@store.local` / `StaffPass123!`
   - **Staff**: `staff@store.local` / `StaffPass123!`

   > **Important:** Change or delete seeded staff/admin passwords before going live in production!

5. **Run the development server**
   ```bash
   python manage.py runserver
   ```
   - Storefront: `http://127.0.0.1:8000/`
   - Admin Panel: `http://127.0.0.1:8000/panel/`

---

## Production / Live Deployment

1. **Create `.env` from `.env.example`**
   ```bash
   cp .env.example .env
   ```
   Update `.env` with production values:
   - Set `DJANGO_DEBUG=False`
   - Set a strong random `DJANGO_SECRET_KEY`:
     ```bash
     python -c "from django.core.management.utils import get_random_secret_key; print(get_random_secret_key())"
     ```
   - Set `DJANGO_ALLOWED_HOSTS=yourdomain.com,www.yourdomain.com`
   - Set `DJANGO_CSRF_TRUSTED_ORIGINS=https://yourdomain.com,https://www.yourdomain.com`
   - If deploying initially over plain HTTP (no SSL certificate yet), temporarily set `DJANGO_SECURE_COOKIES=False` so login and CSRF forms work until HTTPS is enabled.

2. **Collect static files, migrate, and verify deploy checks**
   ```bash
   python manage.py collectstatic --noinput
   python manage.py migrate --noinput
   python manage.py check --deploy
   ```

3. **Start with Gunicorn**
   ```bash
   gunicorn config.wsgi:application --bind 0.0.0.0:8000 --workers 3 --timeout 60
   ```
   WhiteNoise serves compressed static files automatically, and `config/urls.py` serves `media/` uploads when `DJANGO_SERVE_MEDIA=True` (for higher traffic, configure Nginx to serve `/static/` and `/media/` directly and proxy app requests to Gunicorn with `X-Forwarded-Proto: https` and `Host` headers).

4. **Create a real production superuser**
   ```bash
   python manage.py createsuperuser
   ```

---

## Running Tests

Run the full automated test suite:
```bash
python manage.py test
```
