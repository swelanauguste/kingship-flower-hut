# Flower Hunt

A Django storefront with Alpine.js interactions and HTMX catalogue filtering. Customers enquire directly on WhatsApp; there is no checkout or online payment system.

## Run locally

```sh
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
python manage.py migrate
python manage.py seed_products
python manage.py runserver
```

Open http://127.0.0.1:8000. The four reference arrangements are seeded at EC$165, EC$170, EC$425, and EC$165. Each has its own item code, FH-001 through FH-004. The seed command preserves existing edits. Reference photos are displayed with CSS crops to hide screenshot UI; uploaded product photos display normally.

## Manage the catalogue

```sh
python manage.py createsuperuser
```

Sign in at http://127.0.0.1:8000/admin/ to add arrangements, upload photos, edit descriptions and prices, set occasion, and manage availability. Mark one available product as featured to use it in the homepage hero. New products appear automatically. A product without a photo shows a flower placeholder. Product names and descriptions were drafted from the reference photos and can be edited.

WhatsApp messages go to **+1 758 284 5648**, with the item code, name and price prefilled. Customers manually send the message in WhatsApp. Availability, custom requests, collection/delivery, and payment are confirmed in that conversation.

## Verify

```sh
python manage.py check
python manage.py test
```

Alpine.js 3.14.9 and HTMX 2.0.4 are bundled locally in `static/vendor/` (MIT / Zero-Clause BSD respectively). Google Fonts enhances typography; system font fallbacks work offline.

## Production configuration

Set `DJANGO_DEBUG=false`, a random `DJANGO_SECRET_KEY`, and comma-separated `DJANGO_ALLOWED_HOSTS`. `WHATSAPP_NUMBER` defaults to `17582845648` and accepts international digits without `+` or spaces. Run `python manage.py collectstatic` and configure your Django-capable host to serve static files and persistent uploaded media. Use HTTPS and a production WSGI server with `config.wsgi:application`; Django’s development server is for local use. Back up the database and uploaded photos. No admin account or password is seeded.

## Staff area

Open `/staff/` or use **Staff sign in** below the storefront. Staff can search and view the catalogue, create flowers, edit details and photos, mark flowers unavailable, and delete flowers after a confirmation page. Changes appear in the store immediately. Photo uploads accept JPG, PNG and WebP up to 10 MB.

Item codes are generated automatically (`FH-005`, `FH-006`, … after the four starting arrangements). They stay the same when a flower is edited, cannot be changed in the staff form or admin, and are not reused after deletion. The sequence is stored in the database; keep it with your database backups.

To set up the owner account, run:

```sh
python manage.py createsuperuser
```

The owner can sign in at `/staff/` and `/admin/`. To add employees, create users through **Admin → Users**, set a password and enable **Active** and **Staff status**. Every active staff account can manage the full flower catalogue through `/staff/`; Django admin access to other models still requires their corresponding permissions. Removing Staff status revokes catalogue management access. There is no public staff registration. Staff sessions can be ended with **Sign out**.

After updating an existing installation, run `python manage.py migrate` before starting the server. This reserves existing item numbers before automatic numbering begins.

## Docker production deployment

See [deploy/README.md](deploy/README.md) for the Pangolin routing, persistent SQLite/photo volumes, staff account setup, backups, updates, and recovery procedures. Production uses `Dockerfile`, `compose.yaml`, and `.env.production`; no host ports are exposed.
