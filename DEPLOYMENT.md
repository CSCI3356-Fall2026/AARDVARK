# BC Social: Render deployment

## Status and approval gate

Prepared locally on `integration/latest`. Latest `origin/main` (`c1b7584`, seven newer commits) was integrated by fast-forward; uncommitted requirements 7/8 and local test-login work were preserved. No hosting resources have been created, purchased, or updated. No commit or push was made. Review these changes before publishing a release or creating services.

`render.yaml` is a proposed, free-tier Blueprint, not an existing deployment. Its release branch is `deployment/render` and automatic deploys are OFF. After review, publish through the team's normal PR process; do not deploy current remote `main` until it contains this configuration, connection restrictions, and notifications.

## Free-tier scope, cost, card requirements, and deadline

This configuration is for a small 5–10-person course demo. Expected infrastructure bill is **$0 while inside all free allowances**, not a guarantee against metered R2 overages. No paid Render plan, custom domain, persistent disk, paid cron job, or pre-deploy job is required. No resources have been provisioned.

| Service | Selected option | Free limits / card considerations |
| --- | --- | --- |
| Render web | **Free**, one Gunicorn worker / two threads | 750 instance hours per workspace/month; sleeps after 15 idle minutes, wakes in about a minute. Render advertises no card required to start free hosting; account-verification prompts may vary. Avoid adding a payment method if you want excess Render usage to suspend rather than bill. |
| Render PostgreSQL | **Free**, same region as web | One free DB per workspace, 1 GB, expires **30 days after creation**. No managed backups. After expiration it is inaccessible; after the additional 14-day grace period it is deleted. This is not permanent free database hosting. |
| Cloudflare R2 | **Standard**, private bucket | Free allowance: 10 GB-month storage, 1 million Class A requests, 10 million Class B requests monthly; direct egress free. Activating R2 uses a subscription checkout and generally requires a payment method/card even if the invoice stays $0. No Cloudflare Pro subscription is needed. Usage beyond allowance is billable; this is not a hard-capped free product. |
| HTTPS domain | Render-provided `https://<service>.onrender.com` | Included TLS certificate, no domain purchase. |

**Record the database's actual expiry date immediately.** If created December 6, 2026, plan around January 5, 2027, confirming the exact timestamp shown by Render. Export necessary data before expiry. Do not assume the database renews or that deleting/recreating it preserves anything. For use beyond 30 days, stop and choose another reviewed free database provider or export/migrate before the deadline; this configuration cannot remove Render's expiration policy.

For a no-spend demo, use only Standard R2 storage, keep uploads modest (including event originals), monitor usage, and do not enable extra products. R2 needs billing consent even with included usage. If adding a card is unacceptable, **do not activate R2**; another no-card persistent storage integration must be selected and verified first. Local Render files are not a substitute. No paid alternative is activated by this guide.

Official references checked December 6, 2026: [Render free limits](https://render.com/docs/free), [Render no-card/free HTTPS offering](https://render.com/hosting/docker), [R2 free usage](https://developers.cloudflare.com/r2/pricing/), [R2 subscription checkout](https://developers.cloudflare.com/r2/get-started/), [Cloudflare billing](https://developers.cloudflare.com/billing/understand/billing-policy/).

## 1. Review and prepare the release

1. Review the diff on `integration/latest`, including notifications and accepted-connection restrictions. Preserve teammate code and local uncommitted work.
2. Run locally:
   ```sh
   source .venv/bin/activate
   python -m pip install -r requirements.txt
   python manage.py check
   python manage.py makemigrations --check --dry-run
   python manage.py test
   ```
3. Inspect the proposed release file list. Never include `.env`, SQLite databases, `media/`, credentials, test-user data, `accounts/dev_login.py`, `accounts/test_dev_login.py`, `accounts/management/commands/create_local_test_student.py`, or `frontend/templates/accounts/local_login.html`. `.gitignore` excludes these local artifacts; the real files remain on the developer machine. Do not upload a source ZIP containing ignored files.
4. Local test routes/backends are registered only for `DEBUG=True` and explicit `BC_SOCIAL_DEV_LOGIN=1`. Production overrides DEBUG and the flag to false, uses only `bcsocial.auth.GoogleSessionBackend`, and does not import the local route. It works when all local tooling is absent.
5. After approval, use the team's reviewed commit/PR process to publish the reviewed release on `deployment/render`. No Git command in this guide is authorization to publish before review.
6. Back up any existing database and uploads before migrations. The new notifications migration is additive. Campus Hunt's newly integrated initial migration must also be applied.

## 2. Create persistent media storage (only after approval)

1. In Cloudflare dashboard, open **R2 Object Storage**, enable the service after reviewing its billing terms, and create a **Standard**, private bucket, e.g. `bc-social-media`.
2. Keep public access disabled. Create a bucket-scoped API token with Object Read & Write permissions for this bucket only. Save the S3 access key ID and secret in Render's secret environment, not Git.
3. Copy its S3 API endpoint: `https://<ACCOUNT_ID>.r2.cloudflarestorage.com`. Region is `auto`.
4. On the bucket's Settings, configure CORS for the exact production application origins. This is necessary to recrop existing event photos in a browser canvas:
   ```json
   [{
     "AllowedOrigins": ["https://<actual-service>.onrender.com"],
     "AllowedMethods": ["GET", "HEAD"],
     "AllowedHeaders": ["*"],
     "ExposeHeaders": ["ETag"],
     "MaxAgeSeconds": 3600
   }]
   ```
   Add your custom HTTPS application domain if you later use one. Do not put placeholder domains into the real policy. Server-side uploads use the S3 API, so browser PUT permissions are unnecessary.
5. Storage creates expiring signed image URLs (one hour). The bucket stays private. Anyone with a signed photo URL can view it until expiry; these are ordinary site photos, not private chat attachments.
6. Existing uploaded files are NOT automatically moved. If approved existing data must be retained, copy its relative media keys into the bucket under the `media/` prefix (e.g. local `events/photo.png` becomes object key `media/events/photo.png`). Verify reads and original event crops before switching storage. Do not import local fake-account data into production.

## 3. Create Render resources through the dashboard (only after approval)

Preferred Blueprint workflow:

1. Connect the GitHub repository `CSCI3356-Fall2026/AARDVARK` to Render with team approval.
2. Choose **New → Blueprint**, select the reviewed `deployment/render` branch, and select `render.yaml`.
3. Verify BOTH resources say **Free**, region Ohio, and no optional paid products are selected. If Render asks you to upgrade for a feature, stop; do not upgrade. There is no pre-deploy field in this free configuration.
4. Fill `sync: false` secrets using the table below. The database URL comes from the linked database; SECRET_KEY is generated by Render. Let Render create both resources through the Blueprint; do not create a second database manually.
5. Render supplies `RENDER_EXTERNAL_HOSTNAME`; production adds that host and HTTPS origin automatically. Before the first service URL is known, blank ALLOWED_HOSTS/CSRF_TRUSTED_ORIGINS are acceptable only if this Render-provided hostname exists. Set the exact resulting hostname and origin in the dashboard after creation.
6. Keep Auto Deploy OFF for the first deployment and review subsequent releases manually.

Manual dashboard alternative (do not also apply the Blueprint):

1. **New → PostgreSQL**: name `bc-social-db`, database/user `bcsocial`, Ohio, PostgreSQL supported by Django 5.2, **Free**. Do not select a storage upgrade. Restrict external access; the web service uses the internal URL. Record the expiry timestamp and plan manual exports; managed backups are unavailable.
2. **New → Web Service**: GitHub repo above, reviewed release branch `deployment/render`, Python, root directory blank, Ohio, **Free**. Keep the included `onrender.com` domain.
3. Add the environment values below, using the database's **Internal Database URL**. Do not use the developer's SQLite file.
4. Configure the commands and health path from section 5. Turn automatic deployment OFF.

## 4. Environment variables

Use the table below as the environment-variable checklist. Set real values through Render's environment editor. Production does not load the local `.env` when using its documented settings module.

| Name | Value |
| --- | --- |
| `PYTHON_VERSION` | `3.12.12` (tested locally with Python 3.12; confirm Render build logs) |
| `DJANGO_SETTINGS_MODULE` | `bcsocial.settings_production` |
| `SECRET_KEY` | Render-generated value or a new random secret of at least 50 characters; never the development secret |
| `DATABASE_URL` | Linked Render Postgres internal connection string |
| `DATABASE_SSLMODE` | `require`; keep encrypted database connections |
| `ALLOWED_HOSTS` | Exact hostname(s), comma-separated, no scheme or wildcard |
| `CSRF_TRUSTED_ORIGINS` | Exact HTTPS origins, comma-separated |
| `GOOGLE_CLIENT_ID` / `GOOGLE_CLIENT_SECRET` | Google Web Application OAuth client for the production domain |
| `AWS_STORAGE_BUCKET_NAME` | R2 bucket name |
| `AWS_ACCESS_KEY_ID` / `AWS_SECRET_ACCESS_KEY` | Bucket-scoped R2 credentials |
| `AWS_S3_ENDPOINT_URL` | Exact HTTPS R2 S3 endpoint |
| `AWS_S3_REGION_NAME` | `auto` for R2; use actual region for AWS S3 |
| `BC_SOCIAL_DEV_LOGIN` | `0`; production ignores attempts to enable it |
| `WEB_CONCURRENCY` | `1`; two threads for the small free instance |
| `SECURE_HSTS_SECONDS` | `3600` initially; increase after verifying stable HTTPS |

HTTPS redirects, secure session/CSRF cookies, HttpOnly session cookies, Lax same-site cookies, no-sniff, same-origin referrer policy, and DENY framing are enabled in production. Render terminates TLS; Django trusts `X-Forwarded-Proto` behind Render's managed proxy. Never expose this origin directly to an untrusted proxy that allows clients to forge this header.

HSTS subdomains and preload are intentionally disabled. Security checks W005 and W021 are explicitly silenced for that policy only; no other deployment checks are silenced. Do not preload an unverified team domain or affect unrelated subdomains.

## 5. Commands and migrations

Build command:
```sh
bash build.sh
```
This installs pinned dependencies and runs `python manage.py collectstatic --noinput`. It does not migrate or seed data during a build.

Start command (Free-compatible):
```sh
bash start.sh
```

Leave **Pre-deploy Command empty**. `start.sh` runs production checks, `python manage.py deploy_migrate`, then uses `exec` to launch Gunicorn. The custom command acquires a PostgreSQL session advisory lock before applying reviewed migrations. It waits up to 120 seconds for another startup migrator, and releases the lock on success/failure; the DB also releases session locks if the process dies. Migration errors or lock timeout stop startup, so Gunicorn never serves a schema that failed to migrate. Already-applied migrations are skipped normally, including on cold starts.

This lock serializes only processes using this command. Run any separately authorized manual schema changes through the same reviewed procedure. Keep deployments manual and use backward-compatible/additive migrations: a previous web instance may serve requests while a replacement is migrating. The lock is not a substitute for reviewing destructive migrations or making backups.

Final server command executed by the script:
```sh
gunicorn bcsocial.wsgi:application --config gunicorn.conf.py
```

Health check path:
```text
/healthz/
```
It is anonymous, performs `SELECT 1`, returns 200 when the DB works and a generic 503 when unavailable. It bypasses the profile-completion gate and only the health path is exempt from HTTP→HTTPS redirects. It does not claim object-storage readiness.

Free web services have **no Render Shell, SSH, one-off jobs, or pre-deploy commands**. Read production-check and migration results in the deployment logs. To re-run startup checks/migrations, choose Manual Deploy → Deploy latest commit; do not buy a shell/one-off job. To diagnose or export the DB from your own computer, use its external URL only after temporarily allowing your current IP, keep TLS enabled, and remove that allowance afterwards. Never paste the URL in chat, screenshots, or Git. A local Postgres `pg_dump` client can make an encrypted-at-rest backup file under your team's approved handling policy; the Render free DB does not create backups for you.

Do not run `makemigrations` on the server. Commit reviewed migrations in the release instead. Do not run `flush`, reset, or overwrite the DB. Schema migrations do not copy local SQLite records into PostgreSQL. Any approved data transfer needs a separate reviewed backup/import plan and must exclude local test users.

## 6. Google Cloud OAuth

In the team's Google Cloud project, configure an OAuth **Web application** client:

- Authorized JavaScript origin: `https://<actual-service>.onrender.com`.
- Authorized redirect URI: `https://<actual-service>.onrender.com/accounts/google/login/callback/`.
- For a custom domain, add its exact HTTPS origin and callback too. Scheme, hostname, port, trailing slash, and path must match exactly.
- Configure the consent screen/audience with the team's permitted Google Cloud options. If the OAuth project is External and in Testing, add each real BC tester there; campus-wide access may require publishing/verification. An Internal audience requires an appropriate BC-managed Workspace organization.
- Keep local callbacks if teammates need them; do not replace production callbacks with localhost values.

BC Social retains server-side verified-email, exact `bc.edu`, and Google hosted-domain validation. `hd` in the Google account picker is only a hint. The production session backend returns users only when they have valid BC Google claims and never authenticates a username/password. Admin access therefore requires an authenticated BC Google user who separately has an authorized staff role; do not create a production password-login bypass.

Never copy local test-account credentials or the SQLite database to production. `/dev/login/` must return 404 on HTTPS even if someone accidentally sets `BC_SOCIAL_DEV_LOGIN=1`.

## 7. Verification before calling this deployed

1. Confirm build completed, static manifest created, startup migrations succeeded, Gunicorn started, and `/healthz/` returns 200.
2. Confirm HTTP redirects to HTTPS and cookies are Secure. Test `/dev/login/` returns 404 over HTTPS, and passwords cannot authenticate.
3. Sign in with a real verified BC Google account; confirm a non-BC Google account is rejected. Test first-time profile completion and returning sessions.
4. Verify CSS, Bootstrap, map images, profiles and dock. Upload a photo; refresh, redeploy and confirm it persists. Test recropping an existing event photo (R2 CORS).
5. With two real BC users, test connection request → notification → acceptance → direct messaging. Remove connection; verify old history and blocked sends. Test Marketplace listing association, Club/Community/Group memberships, reactions, deletion, read counts and automatic notification updates.
6. Verify Events, RSVPs and organizer notifications; test Campus Hunt schema/features available in the team's code, Clubs, Communities, News and Lost & Found. Configuration does not implement unfinished team features.
7. Test with production PostgreSQL on staging: use the full suite with an isolated test DB and a role allowed to create test databases, not the live production DB. Business tests may use base settings with a PostgreSQL DATABASE_URL override; production-policy tests separately assert DEBUG/auth/storage/security behavior.
8. Review application logs and verify backup/restore procedures. Watch memory/DB connections and polling load before increasing traffic.

## 8. News refresh without paid jobs

Production keeps per-request daemon news refresh disabled. Existing News records remain available; this does not affect messaging, notifications, or other features. The free plan has no dashboard shell or cron job. If a news refresh is needed, run the existing `fetch_news` command from a trusted local environment with the correct remote DB configuration and temporarily IP-restricted external DB access, after team approval. Do not run local commands against production casually. No paid scheduled service is required or created. A separate reviewed automation can be added later; this release does not depend on it.

## 9. Redeployments

After team review and approval, publish the next release on the linked branch. In Render choose **Manual Deploy → Deploy latest commit**. Build/static collection run first; checks and locked migrations run in `start.sh` before Gunicorn binds. Every cold start repeats the migration check safely. Back up the DB/media before risky changes. Do not create a fresh database on every deploy. A code rollback does not undo schema/data migrations; inspect migration compatibility first and restore backups only under an approved recovery plan.

## 10. Troubleshooting

| Symptom | Check |
| --- | --- |
| Missing-variable startup error | Production intentionally fails closed; supply every required secret |
| `DisallowedHost` / health failure | Actual Render/custom hostname must be in ALLOWED_HOSTS |
| CSRF 403 | HTTPS origin, secure cookies, correct forwarded protocol, and exact CSRF_TRUSTED_ORIGINS |
| OAuth redirect_uri_mismatch | Copy the exact callback from the failed request into the Google Web client |
| Non-BC sign-in denied | Expected; use verified `bc.edu` Google claims, including hosted domain |
| Admin password rejected | Expected; production only accepts Google-backed sessions |
| Broken static assets | Check build collectstatic and manifest; don't use runserver in production |
| Missing media / 403 | Bucket credentials/permissions, key prefix `media/`, HTTPS endpoint and region |
| Crop preview blocked | R2 GET/HEAD CORS must allow the actual app origin; new crop JS sets crossOrigin |
| Database health 503 | Internal DATABASE_URL, TLS/SSL mode, migrations and DB availability |
| Gunicorn memory restarts | Keep WEB_CONCURRENCY=1; check logs and reduce workload; no paid upgrade is assumed |
| News stale | Automatic refresh is disabled; see the trusted-local refresh procedure above |
| Service loading slowly | Free web cold start can take about a minute; wait and check logs |
| Database expired | Stop; export before the deadline. A redeploy cannot restore an expired/deleted free DB |
| Migration lock timeout | Another deployment may be migrating; inspect logs, wait, then manually redeploy |

## Local implementation verification and limits

No resources were provisioned. The integrated SQLite suite, fail-closed production-policy tests, Google session-backend tests, health tests, dependency checks, and production static collection were run locally. Production checks use dummy environment credentials and deliberately do not contact live services. There is no PostgreSQL server/container runtime on this machine; actual PostgreSQL migrations/concurrency, R2 I/O, Google production OAuth, and Render health/Blueprint acceptance still require staging verification. Do not describe the application as successfully deployed until section 7 passes on real services.


## Deploy today: dashboard checklist

1. First review this local implementation. It is not on GitHub yet. Only after publication is separately approved should the team publish the release; the current remote branch does not magically acquire local files.
2. Create the R2 **Standard** private bucket only after consenting to its billing subscription/card requirement. Use the bucket-scoped credentials and CORS policy from section 2. Staying below allowance is expected for a small demo, not enforced by the application.
3. In Render choose New → PostgreSQL → **Free**, Ohio, `bc-social-db`. Record the 30-day expiry. If your workspace already has a free DB, reuse it only after verifying ownership and backing up data; do not delete it to make space.
4. Choose New → Web Service → team repository → reviewed release branch → Python → Ohio → **Free**. Root directory blank. Build `bash build.sh`; Start `bash start.sh`; Health `/healthz/`; Pre-deploy blank; Auto Deploy OFF. Alternatively use the free-only Blueprint (not both workflows).
5. Add every variable in section 4, with the internal PostgreSQL URL, WEB_CONCURRENCY=1, and BC_SOCIAL_DEV_LOGIN=0. Use Render's included hostname for ALLOWED_HOSTS and its HTTPS origin for CSRF_TRUSTED_ORIGINS. Production also recognizes RENDER_EXTERNAL_HOSTNAME automatically.
6. Configure the exact free-domain Google callback and add all 5–10 real BC testers to the Google consent screen's test users if the OAuth application remains in Testing. Put the client credentials in Render's environment. No new Google password login is introduced.
7. Deploy and inspect logs: dependency install → collectstatic → deployment checks → locked migrations → Gunicorn. Confirm health 200, login restrictions, static assets, uploads, messages, notifications, and a redeploy preserving DB/media. First real PostgreSQL/R2/Google verification still happens here, not in the local mock checks.
8. Keep Render free usage within allowance, monitor R2 storage/request usage, and schedule a manual DB export before expiry. No paid service is part of this configuration, but R2 overages can cost money and Render Free Postgres is time-limited.
