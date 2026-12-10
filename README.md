# Flower Hut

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

## SEO, usage and monitoring

Public pages include canonical URLs, unique descriptions, Open Graph/Twitter metadata, and safe JSON-LD for the florist, website, products, prices in XCD, availability, and breadcrumbs. `/sitemap.xml` lists public pages and `/robots.txt` points crawlers to it. Staff/admin/error pages are marked `noindex`; filtered catalogue URLs canonicalize to the home page and are not indexed. Production static assets use hashed filenames so updates are not hidden by browser caches. The footer credits [kingship](https://kingship.info) in lowercase.

**Only active superusers** can open `/staff/insights/`, including its HTMX responses. Ordinary staff receive HTTP 403 and do not see the menu link. Flower management remains available to active staff.

The dashboard shows page views, popular flowers, WhatsApp link opens, search/filter interactions, broad referrer/device categories, daily trends, application response times, HTTP errors, uptime samples, latest backup time, and free disk space. Counts are interactions, not unique visitors, messages sent, or completed orders. Counting begins when this release is deployed; there is no historical backfill. Usage statistics exclude signed-in staff, recognised bots, Do Not Track and Global Privacy Control requests. Referrer categories are based on individual page requests, not visitor attribution. Some bots can evade user-agent detection.

Analytics use daily aggregates in SQLite, without analytics cookies, visitor identifiers, raw IP addresses, full user-agent strings, referring URLs or search text. Public details are available at `/privacy/`. Operational metrics include protected routes but store only route names, status codes, counts and timing totals. Live data is automatically pruned after 90 days by the monitor service; recovery backups have their separate retention.

The `monitor` Docker service checks the public HTTPS health endpoint and actual storefront content about once per minute, records failures and restarts automatically. It also prunes old analytics. It has no Docker socket access. Stale monitoring is highlighted in the dashboard after three minutes. Availability is a percentage of samples since monitoring began, not a historical SLA. No email, SMS or third-party alert integration is configured. Application and proxy logs remain available through Docker.

Set `SITE_URL` to the public canonical HTTPS origin if the domain changes. Set `INSIGHTS_ENABLED=false` to disable usage/request aggregation. To probe immediately:

```sh
docker compose exec monitor python manage.py monitor_store --once
```

To create your first superuser in production:

```sh
docker compose exec app python manage.py createsuperuser
```

## Approximate visitor locations

The superuser-only Usage & health dashboard also shows daily country and city totals for newly recorded page views. Existing page views cannot be located retrospectively. Location totals follow the same 90-day retention and the same staff/bot/DNT/GPC exclusions as other usage statistics. Counts are page views, not unique visitors.

Client IPs are read transiently from the trusted proxy path and looked up locally with DB-IP City Lite. Only country code/name, city, lookup status, date and count are stored. No IP addresses, coordinates or visitor identifiers are added to the analytics database, and no visitor IP is sent to an external API. Unknown/private/malformed addresses and missing database entries are shown as unknown. IP geolocation is approximate, especially for VPNs and mobile networks. Data attribution appears on the dashboard and privacy page: [IP Geolocation by DB-IP](https://db-ip.com), [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/).

Production keeps the database in the `flower-hunt-geoip` volume. `geoip-init` installs the current monthly release before the app starts; the monitor checks daily and refreshes when a new monthly release is needed. Downloads are bounded, validated and atomically installed, preserving the previous database on failure. The dashboard indicates missing or stale data. To update manually:

```sh
docker compose run --rm --no-deps geoip-init
```

For local development:

```sh
python manage.py update_geoip
```

Local loopback/private requests show unknown locations. Do not trust arbitrary forwarded headers to simulate real visitors.

## Local WhatsApp enquiry form

Product cards and product pages now open a short enquiry form. Customers choose a preferred date, collection or delivery, an optional card message, and a town/area when requesting delivery. The next step shows an editable WhatsApp draft; the final button opens WhatsApp, where the customer chooses whether to send it. Availability, final price and delivery options are confirmed in the chat. Enquiry details are processed in POST requests and are not saved in the site's database or analytics.

For local testing, seed the reference arrangements without overwriting existing edits:

```sh
python manage.py migrate
python manage.py seed_products
python manage.py runserver 8009
```

Open `/flowers/FH-002/enquire/?demo=collection` or `/flowers/FH-002/enquire/?demo=delivery`. The local example links fill a date seven days ahead and fictional card text; the delivery example uses Castries as the area. Example links and prefilled demo values are available only with `DJANGO_DEBUG=true`. Review and Edit stay on the website; only Open WhatsApp leaves it. Merely reviewing a draft does not increment WhatsApp-open analytics.

Run `python manage.py test` to verify date validation, conditional delivery requirements, editing, CSRF protection, message encoding, current prices, and unavailable arrangements. Tests inspect redirects without contacting WhatsApp. No database migration is needed for the enquiry feature. The gateway configuration includes larger response-header buffers for long Unicode WhatsApp drafts when this local change is deployed later.

## Staff enquiry tracking (local)

Active staff can open `/staff/enquiries/` from the **Enquiries** menu. Record enquiries manually after a customer contacts the shop; website drafts and WhatsApp opens do not create records or confirm orders. The separate Usage & health dashboard remains superuser-only.

Each record includes a stable `ENQ-00001` reference, customer name and optional WhatsApp number, catalogue flower or custom request, quantity, preferred date, delivery/collection details, card message, optional quoted total, and staff notes. Statuses are **New → Confirmed → Ready → Completed**, with **Cancelled** for requests that will not proceed. Staff can reopen or correct a status, and history records the actor and change. No messages or payments are sent automatically.

The list defaults to open enquiries and supports customer/phone/item/reference search, status and due-date filters, and pagination. Past dates are allowed for backfilling; only open enquiries with past dates are flagged overdue. Product names/codes are snapshotted so records remain understandable if catalogue flowers change or are deleted. Concurrent edits and status updates use revision checks; stale submissions do not overwrite newer work.

Apply the migration and create fictional local samples:

```sh
python manage.py migrate
python manage.py seed_staff_enquiries
```

This seeds six clearly labelled demo enquiries covering all statuses, a custom arrangement and an overdue follow-up. No customer phone numbers are seeded. The command refuses to run with `DJANGO_DEBUG=false` and preserves edits when repeated.

Customer enquiries and notes are private staff records, distinct from anonymous usage analytics. They are included in SQLite backups and are not removed by the 90-day analytics pruning job. There is no hard-delete action in the staff UI; use Cancelled to close an enquiry that will not proceed. Access requires an active staff login, CSRF protects changes, and staff pages are not indexed or cached.
