# Production on .157 with Pangolin

The checkout is `/home/kingship/kingship-flower-hunt` on `10.104.20.157`.

Traffic: `https://flower-hut.kingship.info` → Pangolin → existing Newt site `axis` → `flower-hunt-web:8080` on `shared-proxy` → Nginx → Gunicorn → SQLite.

Only the gateway joins `shared-proxy`. No service publishes a host port. The app runs as UID 10001, the gateway as UID 101, with read-only root filesystems and writable volumes for runtime data. HTTP is redirected to HTTPS. Pangolin supplies TLS and overwrites the forwarded scheme; the private gateway preserves it for Django’s secure cookies and CSRF checks. Do not publish Gunicorn directly.

## First installation

```sh
cp .env.production.example .env.production
chmod 600 .env.production
# Edit DJANGO_SECRET_KEY to a fresh long random value; never commit this file.
docker network inspect shared-proxy >/dev/null
docker compose config --quiet
docker compose build
docker compose up -d --wait
```

The entrypoint migrates the database and collects static assets. Only a new, empty database gets the four starting arrangements, so restarting does not restore products staff have deleted. Do not scale the app service with SQLite. The single Gunicorn process uses four threads; SQLite has a 30-second busy timeout and IMMEDIATE transactions.

In Pangolin use the existing Flower Hut HTTPS resource, site `axis`, protocol `http`, target hostname `flower-hunt-web`, port `8080`. DNS points to the Pangolin server, and Pangolin manages the certificate. Public customers must be able to browse without Pangolin SSO; the Django staff and admin pages always require their own login.

## Staff account

Create the shop owner interactively; no production password is shipped or generated:

```sh
docker compose exec app python manage.py createsuperuser
```

Sign in at `https://flower-hut.kingship.info/staff/`. The store starts with WhatsApp enquiries and catalogue management. After the client has paid, a superuser can turn on the in-app workflows from **Store features**. With workflows enabled, the owner can add staff or managers through **Staff & progress → Add staff** at `/staff/team/`. Existing staff can be promoted through `/admin/` by adding them to the **Managers** group. Managers can add regular staff and review staff enquiry, order and payment progress. Migrations create the Managers group without seeding accounts or passwords.

## Persistent data

| Docker volume | Contents |
| --- | --- |
| `flower-hunt-database` | `/data/db.sqlite3` and SQLite journal files |
| `flower-hunt-media` | Staff-uploaded product photos |
| `flower-hunt-static` | Collected static files; regenerated at startup |
| `flower-hunt-backups` | SQLite snapshots and photo backup archives |

Rebuilding or recreating containers preserves these volumes. **Do not use `docker compose down -v`** on a live store.

## Backup and restore

```sh
./scripts/backup.sh
```

This uses SQLite’s online backup API, verifies snapshot integrity, and archives it with uploaded photos. Archives are private (mode 600). Backups do not contain `.env.production`, so preserve that file securely alongside your recovery process.

The `backup` Docker service runs this daily at **06:15 UTC / 02:15 Saint Lucia**, with three attempts five minutes apart if a backup fails. It mounts the live database and uploaded photos read-only. Archives remain until you remove them. Copy backups off the server regularly. To export an archive:

```sh
docker compose cp app:/backups/flower-hunt-TIMESTAMP.tar.gz ./
```

To restore, stop only this stack with `docker compose stop`; extract a trusted backup into a temporary directory; copy `db.sqlite3` into the database volume and `media/` into the media volume using a one-off `docker compose run --rm --no-deps --user 0 --entrypoint sh app` maintenance container. Restore ownership to UID/GID `10001:10001`, then `docker compose up -d --wait`. Keep an untouched copy of the current volumes before replacing data.

## Updates and verification

```sh
./scripts/backup.sh
# Update the source, set a new IMAGE_TAG in .env, and keep the prior image tag.
docker compose build
docker compose run --rm --no-deps -e DJANGO_DEBUG=true -e SQLITE_PATH=/tmp/test-store.sqlite3 app python manage.py test
docker compose up -d --wait
docker compose ps
docker compose exec app python manage.py check --deploy
curl --fail https://flower-hut.kingship.info/healthz/
```

Tests use a temporary test database and do not change store data. The health endpoint checks that the product table is readable, and returns no customer or staff data.

`check --deploy` intentionally reports the HSTS subdomain/preload advisories: only this hostname is configured, and the site has not been enrolled in a browser preload list. HTTPS redirection, secure cookies, and HSTS for this hostname are enabled.

For an application rollback, restore the previous `IMAGE_TAG` in `.env` and run `docker compose up -d --no-build --wait`. If the release changed the schema incompatibly, restore the matching database/media backup while the app is stopped.

## SEO and superuser insights

This release adds `/sitemap.xml`, `/robots.txt`, canonical/social metadata, product structured data and a lowercase `kingship` footer credit. Search engines still need to discover and crawl the pages. Submit `https://flower-hut.kingship.info/sitemap.xml` through your Search Console account if you use one.

The usage/health dashboard is at `/staff/insights/` and is **superuser-only**. Ordinary flower-management staff cannot read it or its HTMX responses. Create the owner using `docker compose exec app python manage.py createsuperuser`; no default credentials are shipped.

The additional `monitor` service uses the same app image, probes the public HTTPS site about once per minute, and writes samples into the existing persistent database. It joins `shared-proxy` for outbound connectivity and exposes no ports. `docker compose logs --tail=30 monitor` shows probe results. Restart policies and Docker health checks remain enabled. Alerts are visible in the dashboard and container logs; no outbound notifications are configured.

Daily aggregate usage, HTTP metrics and uptime samples are retained for 90 days. Backups include these tables. Production asset URLs are content-hashed by `collectstatic`; leave the generated static volume intact until the next successful collection.

## Location analytics and the trusted proxy path

Location totals are available only to active superusers under `/staff/insights/`. New page views are looked up against the local DB-IP City Lite database; raw addresses and coordinates are not persisted in application analytics. Earlier views remain without location data, and unknown locations are labelled explicitly. The database and its CC BY 4.0 attribution are documented in the main README and public privacy page.

The `.157` gateway uses Nginx Real IP with an explicit trust list: Newt's `shared-proxy` address `172.24.0.8/32` and the Pangolin edge `64.188.8.157/32`. Recursive X-Forwarded-For resolution stops at the first untrusted address. Nginx always overwrites `X-Flower-Hunt-Client-IP`; Django accepts that normalized header only from `GEOIP_TRUSTED_PROXY_CIDRS` (the app/gateway backend network, currently `192.168.128.0/20`). It never takes the first arbitrary X-Forwarded-For value. Gateway access logs retain the original proxy connection address rather than the normalized visitor address.

After changing Newt addresses or recreating Docker networks, inspect those networks and update the gateway trust list / `GEOIP_TRUSTED_PROXY_CIDRS` accordingly. The app fails closed to unknown location if the trusted path is missing; do not widen the trust list to all private ranges or the entire internet. Gunicorn remains unpublished.

The `geoip-init` service stores data in `flower-hunt-geoip`, which the app mounts read-only and the monitor mounts read/write for monthly updates. This is a public reference dataset and can be re-downloaded; location totals are in SQLite and are included in normal store backups. Update with `docker compose run --rm --no-deps geoip-init`. Stale/missing database notices appear only in the superuser dashboard. No external IP lookup API, account, tracking cookie or browser location permission is required.

When deploying an Nginx configuration change, recreate the gateway so its configuration bind mount is refreshed:

```sh
docker compose up -d --force-recreate --no-deps --wait gateway
```
