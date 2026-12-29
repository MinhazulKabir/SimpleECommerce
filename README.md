# AuroraStore

A Django storefront and staff dashboard with a responsive Liquid Glass theme.

Customers can compare products, choose sizes, save addresses, apply coupons and download PDF invoices. Staff manage inventory, orders and deliveries at `/panel/`. Administrators also manage staff accounts.

## Run locally

Use Python 3.12+ and SQLite. No external services or frontend build are required.

```bash
python -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python manage.py migrate
python manage.py seed_db        # Optional demo catalog and orders
python manage.py createsuperuser
python manage.py runserver
```

Open [the store](http://127.0.0.1:8000/) or [the panel](http://127.0.0.1:8000/panel/). The seed command creates no logins. Set a private `DJANGO_SECRET_KEY` in a local `.env` to keep sessions across restarts.

## Verify changes

```bash
python manage.py check
python manage.py makemigrations --check --dry-run
python manage.py test
```

## Deploy over HTTPS

- **Upgrading from a previous checkout?** Back up `db.sqlite3` outside the repository before pulling. The database is no longer tracked. Rotate any previously shared keys and demo passwords.
- Use [`.env.example`](.env.example) as a reference. Set `DJANGO_DEBUG=False`, explicit allowed hosts and a unique random secret of at least 50 characters. Keep secrets out of Git.
- Terminate TLS at a trusted proxy. Set `DJANGO_TRUST_PROXY_SSL=True` only if it overwrites `X-Forwarded-Proto`. Cap request sizes. Only list proxy IPs in `DJANGO_TRUSTED_PROXY_IPS` if they overwrite `X-Real-IP` with the client address for login limits.
- Use persistent storage for the database and `/media/`. Serve uploads as static files with script execution disabled. Product photos accept still JPEG, PNG and WebP up to 5 MiB and 16 megapixels.
- Run `python manage.py migrate`, `python manage.py collectstatic --noinput` and `python manage.py check --deploy` with production settings. Start Gunicorn with `gunicorn config.wsgi:application`.

Django reports W005 and W021 by default. Enable HSTS for all subdomains only once each supports HTTPS. Enable preload only after reviewing its long-term requirements.

## Code map

| Directory | Responsibility |
| --- | --- |
| `accounts/` | Login limits, registration and profiles |
| `store/` | Catalog, cart, checkout and invoices |
| `panel/` | Staff tools, [shared styles](panel/static/panel/css/admin.css) and [scripts](panel/static/panel/js/admin.js) |
| `config/` | Settings, routing, middleware and logging |
