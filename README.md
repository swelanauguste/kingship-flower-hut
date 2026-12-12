# Flower Hut

A Django storefront with Alpine.js interactions and HTMX catalogue filtering. Customers enquire on WhatsApp or call Flower Hut. An optional in-app workflow lets staff handle website enquiries, confirm orders and record manual payments.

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

Customers can reach Flower Hut at **+1 758 284 5648** on WhatsApp or by phone. A flower’s WhatsApp link prefills the item code, name and price.

## Verify

```sh
python manage.py check
python manage.py test
```

Alpine.js 3.14.9 and HTMX 2.0.4 are bundled locally in `static/vendor/` (MIT / Zero-Clause BSD respectively). Google Fonts enhances typography; system font fallbacks work offline.

## Production configuration

Set `DJANGO_DEBUG=false`, a random `DJANGO_SECRET_KEY`, and comma-separated `DJANGO_ALLOWED_HOSTS`. `WHATSAPP_NUMBER` accepts international digits without `+` or spaces and defaults to `STORE_PHONE` (`17582845648` by default). Run `python manage.py collectstatic` and configure your Django-capable host to serve static files and persistent uploaded media. Use HTTPS and a production WSGI server with `config.wsgi:application`; Django’s development server is for local use. Back up the database and uploaded photos. No admin account or password is seeded.

## Staff area

Open `/staff/` or use **Staff sign in** below the storefront. Staff can search and view the catalogue, create flowers, edit details and photos, mark flowers unavailable, and delete flowers after a confirmation page. Changes appear in the store immediately. Photo uploads accept JPG, PNG and WebP up to 10 MB.

Item codes are generated automatically (`FH-005`, `FH-006`, … after the four starting arrangements). They stay the same when a flower is edited, cannot be changed in the staff form or admin, and are not reused after deletion. The sequence is stored in the database; keep it with your database backups.

To set up the owner account, run:

```sh
python manage.py createsuperuser
```

The owner can sign in at `/staff/` and `/admin/`. When in-app workflows are enabled, add employees under **Staff & progress → Add staff** at `/staff/team/`. Superusers can choose **Staff** or **Manager** when creating an account. To promote an existing employee, use **Admin → Users**, enable **Active** and **Staff status**, and add them to the **Managers** group. Every active staff account can manage the full flower catalogue through `/staff/`; Django admin access to other models still requires their corresponding permissions. Removing Staff status revokes catalogue management access. There is no public staff registration. Staff sessions can be ended with **Sign out**.

After updating an existing installation, run `python manage.py migrate` before starting the server. This reserves existing item numbers before automatic numbering begins.

## Docker production deployment

See [deploy/README.md](deploy/README.md) for the Pangolin routing, persistent SQLite/photo volumes, staff account setup, backups, updates, and recovery procedures. Production uses `Dockerfile`, `compose.yaml`, and `.env.production`; no host ports are exposed.

## SEO, usage and monitoring

Public pages include canonical URLs, unique descriptions, Open Graph/Twitter metadata, and safe JSON-LD for the florist, website, products, prices in XCD, availability, and breadcrumbs. `/sitemap.xml` lists public pages and `/robots.txt` points crawlers to it. Staff/admin/error pages are marked `noindex`; filtered catalogue URLs canonicalize to the home page and are not indexed. Production static assets use hashed filenames so updates are not hidden by browser caches. The footer credits [kingship](https://kingship.info) in lowercase.

**Only active superusers** can open `/staff/insights/`, including its HTMX responses. Ordinary staff receive HTTP 403 and do not see the menu link. Flower management remains available to active staff.

The dashboard shows page views, popular flowers, WhatsApp enquiry clicks, website form submissions, search/filter interactions, broad referrer/device categories, daily trends, application response times, HTTP errors, uptime samples, latest backup time, and free disk space. WhatsApp click totals include general and flower enquiry links, and the popular flowers table shows clicks by flower. Clicks continue to count in limited mode and include any retained historical WhatsApp click totals. Customers send their messages in WhatsApp. Search for the prefilled tag `[Flower Hut website enquiry]` there to identify messages sent with the tag intact. Usage statistics exclude recognised bots, Do Not Track and Global Privacy Control requests. Signed-in staff contribute only to WhatsApp link counts. Referrer categories are based on individual page requests, not visitor attribution. Some bots can evade user-agent detection.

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

## Website enquiries, orders and manual payments

In-app workflows start disabled. After the client has paid, sign in as a superuser and choose **Store features → Enable in-app workflows** at `/staff/settings/`. This opens website enquiries, staff enquiries, orders and manual payment records, and Staff & progress. The switch saves to the database and can be turned off again without losing records. WhatsApp enquiries and catalogue management are available in both modes.

With workflows enabled, customers choose **Submit enquiry** on a flower or visit `/enquire/` for a custom request. The form collects name, phone, quantity, preferred date, collection/delivery area, card message and optional request notes. Review and edit are private POST requests. Only the final **Submit enquiry** saves a staff record and displays its `ENQ-00001` reference. Staff confirm availability and the order with the customer.

Essential sessions bind submission keys to the browser, prevent repeat submissions and keep confirmation references private. CSRF, a hidden spam trap and a five-submissions-per-session/hour limit protect the form. This is basic abuse protection; a fresh session can bypass the limit. Enquiry contents do not enter anonymous analytics. The superuser-only usage dashboard shows a count for successful website form submissions.

Active staff use `/staff/enquiries/` to follow up website, phone and in-person requests. The default queue excludes enquiries already converted to orders; All enquiries retains them. Notes and revision-checked edits keep an actor/time history. Existing enquiries and their statuses remain intact after migration; they are never automatically treated as orders or paid.

From an enquiry, **Confirm & create order** requires a customer phone number, agreed date, flowers subtotal, and explicit availability/contact/price confirmation. For delivery, enter the full address and the fee agreed for that location. Enter `0` for free delivery. The app adds the fee to the subtotal and uses the total for payment tracking. Existing orders retain their original totals. Conversion is atomic and creates exactly one `ORD-00001` per enquiry. Order details are snapshots: catalogue or enquiry edits do not change the agreement. For a changed agreement, preserve the old order, record the reason, and create a new enquiry/order.

`/staff/orders/` supports customer/item/reference search, order status filters, payment balance filters and pagination. Order statuses are **Confirmed → Preparing → Ready → Completed**, or **Cancelled** with a required reason. Staff can adjust preparation stages; closed orders cannot be reopened. Order status and payment status are independent: an order may be confirmed with a deposit or completed with a balance outstanding.

Record money already received using **Cash**, **Bank transfer** or **Other**, with date, receipt/reference and notes. Amounts use decimal EC dollars. Positive payments up to the current balance are accepted, including deposits; negative, future-dated, duplicate, stale or excess payments are rejected. Payments can be added after completion to settle an outstanding balance, but not after cancellation. No funds are collected or transferred. There is no payment edit/delete action.

When staff confirm an order with a valid customer phone number, the app opens a WhatsApp draft in a new tab. The draft includes the order reference, flowers, collection or delivery date, any recorded delivery fee, agreed total, payment received, current balance and a customer tracking link. Staff review and send the draft in WhatsApp. They can reopen it from **Send order confirmation on WhatsApp** on the order page.

Customers with the tracking link can see the order’s current status and scheduled collection or delivery date without signing in. The page omits customer contact details, addresses, payments and notes. The tracking page is available while in-app workflows are enabled.

Superusers can void a **recording error** with a reason; the original amount, method, reference, actor and date stay visible alongside the correction and approver. This is not a refund. Cancellation does not erase receipts or return money; cancelled orders with receipts show a refund-review notice. Actual refunds and numbered invoices/PDFs are the next phase and are not implemented in this release. Do not use payment voids to represent returned money. Do not record card numbers or bank credentials in notes.

For local testing:

```sh
python manage.py migrate
python manage.py seed_products
python manage.py seed_staff_enquiries
python manage.py seed_orders
python manage.py runserver 8009
```

Enable the workflows from **Store features** using an existing superuser or one created with `python manage.py createsuperuser`. The order seed adds three clearly labelled fictional examples: unpaid, partially paid and paid. It preserves records when rerun and refuses production (`DJANGO_DEBUG=false`). No real customer contact numbers are seeded. To test conversion yourself, add a fictional test phone to an unconverted demo enquiry. `/flowers/FH-002/enquire/?demo=collection` or `?demo=delivery` prefills a local form only with DEBUG enabled; the final submission still requires an explicit click.

Migration `0009` adds the workflow setting and preserves existing records. The Docker entrypoint applies migrations on startup. Follow the existing backup and rebuild procedure for production and keep demo records local.

Customer enquiries, order agreements, payment receipts and history are private staff records included in database backups. They are separate from anonymous usage analytics and are not pruned by the 90-day analytics retention job. Staff pages require active staff access and use no-store/noindex responses. History is retained by the application; it is not a tamper-proof accounting ledger for database administrators.

## Managers and staff progress

Run `python manage.py migrate` to install the Managers group and its staff-management permission. A superuser can create the first manager under **Staff & progress → Add staff**, or assign an existing active staff user to **Managers** in Django admin. No account or default password is seeded.

Managers keep the normal staff tools and can add regular staff accounts and review each employee’s enquiry, order-stage and payment activity at `/staff/team/`. The activity view shows who made each recorded change, when it happened, and the current enquiry/order status, with links to the full record. Counts reflect records worked on, not assignments or individual performance scores. Catalogue edits are not included in this history.

Managers cannot create managers or superusers, change permissions, access Usage & health, or void payments. Superusers retain access to every function, including staff management, manager creation, Django admin, insights and payment voids. Only superusers should be granted user/group editing permissions in Django admin. Remove the Managers group to revoke the manager role; remove Staff status or disable the account to revoke staff-area access. Manager creation and progress pages use the same private, no-store/noindex protections as other staff pages. Deploy these changes through the existing backup, rebuild and migration process.

For local demo accounts and attributed progress, run `python manage.py seed_team`. This seeds the existing fictional enquiries/orders plus `demo-manager`, `demo-staff-anna` and `demo-staff-jay`. Random passwords are printed only when accounts are first created. Rerunning preserves existing passwords, account roles and staff edits. The command refuses production (`DJANGO_DEBUG=false`).

For a fuller local demo, run `python manage.py seed_workflows`. This includes `seed_team`, adds three placeholder flowers with **Photo pending**, and seven additional enquiry examples covering overdue follow-up, every order stage, unpaid/deposit/full payments, and attributed staff/manager activity. All customers and receipts are fictional. Rerunning preserves existing records and uploaded photos; production seeding is refused.
