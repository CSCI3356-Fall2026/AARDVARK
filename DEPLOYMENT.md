# BC Social: free, no-card Render deployment

## Current release and authorization

Deploy only branch **deployment/render** of `CSCI3356-Fall2026/AARDVARK`. Main stays unchanged. The release includes accepted-connection direct messaging, notifications, integrated teammate features, production security settings, and PostgreSQL-backed uploads. Automatic service deployment and Blueprint auto-sync must remain OFF.

Only free Render resources are authorized: one Free web service and one Free PostgreSQL database in **Ohio**, My Workspace. Do not activate R2, Cloudinary, a paid database/service, billing, disks, paid cron jobs, or any subscription needing payment information. No external media provider is required.

## Deployed service (December 6, 2026)

- Website: https://bc-social.onrender.com
- Dashboard: https://dashboard.render.com/web/srv-dcai1g97lnhs73bkbqa0
- Service: `srv-dcai1g97lnhs73bkbqa0`, My Workspace, **Free**, **Ohio**, image-backed, automatic deploys OFF.
- Current release commit: `11a878132f1ba616216dd467326d10567e0ade65` on `deployment/render`; includes the approved Messages, Events dashboard, and event-detail layouts.
- Private image: `ghcr.io/pafos1k/bc-social@sha256:204ef503b478c621448f40fd3edc3633b9c86326273d03e3361c99e3b3ec1d9c`.
- Latest filter/navigation fix: `dep-dcaqbhh7lnhs73cfig2g`, confirmed **Live**. Custom ranges reveal From/To inputs with CSS, require at least one date, and include both bounds. Visible Apply/Clear controls submit native GET forms; presets clear stale ranges, sorting offers Soonest/Latest only, and shared dock dimensions stay consistent. Verified with 194 local Django tests, 188 release-image tests and Chrome interaction checks.
- Reference-layout deployment: `dep-dcaq5cou01pc73e2sndg`, confirmed **Live**. Public health and all four updated reference CSS assets return 200. Local watcher baseline was advanced to this verified source commit.
- Initial deployment: `dep-dcai1gh7lnhs73bkbs10`, confirmed **Live**. Startup checks and all migrations succeeded, including messaging, notifications and database media storage. Render registry credentials use a separate read-only package token.
- Verified publicly: HTTPS landing and health return 200, all three landing-page static assets return 200, security headers are present, protected routes redirect to sign-in, and `/dev/login/` returns 404.
- OAuth initiation uses `hd=bc.edu` and the correct production callback, but Google currently returns `redirect_uri_mismatch`. The Google Cloud OAuth owner must add `https://bc-social.onrender.com/accounts/google/login/callback/` and origin `https://bc-social.onrender.com` to the existing Web client, preserving localhost entries. End-to-end real-account sign-in and authenticated hosted uploads remain unverified until this is done.
- Database networking remains private: external connections are blocked. Do not open external access just to run a dashboard/MCP query. Production migrations were verified in startup logs and database connectivity through the live health endpoint.
- No hosting payment information, paid plan, source mirror, organization integration, or GitHub Actions was used. Main was unchanged.

## $0 scope and expiration

Render's free web service includes a free HTTPS `onrender.com` domain and can start without a card. It sleeps after 15 minutes idle, can take about one minute to wake, and shares 750 free instance hours/month with the workspace. At usage limits, a workspace without payment information may have services/builds suspended. Do not add billing to bypass limits.

Free PostgreSQL is **1 GB** and expires **30 days after creation**; it is then inaccessible and deleted after the additional grace period. It has no managed backups. Record the dashboard expiry timestamp and arrange an export BEFORE expiry. This is a free course demo, not indefinite free hosting. No app setting can remove Render's expiration. All photos are lost along with database records if the free database is deleted without an export.

References: [Render free limits](https://render.com/docs/free), [Render free HTTPS/no-card offering](https://render.com/hosting/docker). If any provider requests a card or billing commitment, stop rather than approve it.

## Persistent uploads: no storage account or payment information

`mediafiles.storage.DatabaseMediaStorage` implements Django's storage API using `StoredFile` database records (`bytea` in PostgreSQL). Existing profile/listing/event/club/community/Lost & Found ImageFields use it automatically in production. Local development continues to use filesystem media and SQLite unless explicitly overridden for tests.

- Original names and image bytes are stored in PostgreSQL, not Render's ephemeral filesystem.
- Model migration `mediafiles/0001_initial.py` creates the additive storage table. Existing records are not reset.
- Cover originals remain available for recropping. `.open()`, `.size`, `.url`, `.exists()`, and `.delete()` work through the database backend.
- URLs are same-origin `/uploads/<signed-token>/`, valid for one hour. No CORS/bucket configuration is needed. The endpoint sends safe content types, no-sniff, and private/no-store cache headers. A signed photo URL is a bearer link until expiry, not a private-message attachment.
- Maximum file is 10 MB at storage level (individual feature forms may impose lower limits); total image bytes are capped at **200 MB** to leave space within the 1 GB free database for other data, indexes and database overhead. PostgreSQL upload allocations are serialized using an advisory transaction lock. Limit failures show an upload-limit page instead of overwriting data.
- Database storage counts event originals and crops separately. Replace/clear cleanup depends on each feature's existing cleanup behavior; monitor accumulated photos and do not assume all replaced files are automatically garbage-collected.
- Backups must include the full database to preserve both images and app records.

Existing local files are not automatically imported. Do not copy your local SQLite DB or test accounts to the hosted database. If the team needs existing uploads/data migrated, do that under a separate reviewed import plan.

## Preferred deployment: local private image (no organization integration)

Use this workflow instead of the Git-backed Blueprint sections below. No GitHub Actions, source-code mirror, organization setting changes, or public image is needed. `render.yaml` remains the optional Git-backed configuration; do not create its database again.

**Registry:** `ghcr.io/pafos1k/bc-social`, owned by Pafos1k and kept **private**, without linking it to a source repository. GitHub currently provides Container Registry storage and bandwidth free, including private containers; no payment method is required. This exemption differs from other GitHub Packages quotas. Review [GHCR billing](https://docs.github.com/en/billing/concepts/product-billing/github-packages) before future deployments because the policy can change. Render supports private GHCR images on Free web services. If any account requests billing, stop.

### Build and publish on your Mac

Install a free Docker runtime (Colima plus Docker CLI and Buildx, or a locally permitted Docker Desktop installation). Start Colima with `colima start --vm-type vz --vz-rosetta --cpu 2 --memory 3 --disk 15` on Apple Silicon. No cloud build service is involved.

1. Work in the official AARDVARK checkout on `deployment/render`. Review and commit release changes first. Never include local login helpers, credentials, databases, or uploads.
2. Run `bash scripts/build-image.sh`. It archives only committed HEAD, applies an application-only `.dockerignore`, collects WhiteNoise assets without production credentials, and builds **linux/amd64**. The image runs as a non-root user and uses existing `start.sh` for locked migrations then Gunicorn.
3. Create a personal GitHub **classic** token with `write:packages` and `read:packages`. Keep it separate from the existing source-repository login. No organization authorization is needed for this personal package.
4. Run `.venv/bin/python scripts/publish-image.py` in your local terminal. Enter the token at the hidden prompt, never in a shell command or chat. It checks personal ownership and rejects an existing public/internal package, uses temporary Docker credentials, publishes, verifies private visibility, and prints the image digest. Initial CLI publication defaults to private. Do not change package visibility.
5. Use the printed immutable `ghcr.io/pafos1k/bc-social@sha256:...` reference on Render. Keep the previous digest for rollback.

### Create the image-backed Render service once

1. Render → My Workspace → New → Web Service → **Existing Image**. Enter the private image digest.
2. Add a GitHub registry credential, username `Pafos1k`, using a **separate classic token with only `read:packages`**. Do not give Render the publishing token or source-repository access.
3. Choose name `bc-social`, region **Ohio**, plan **Free**. Use image CMD; no build command and no pre-deploy command. Health path `/healthz/`. Automatic deploys OFF. Do not enable disks, paid instances, or billing.
4. Reuse existing `bc-social-db` (`dpg-dcah78lg1s2s73b41mt0-a`) in Ohio. In its Connect panel copy the **internal** PostgreSQL URL directly into Render's secret `DATABASE_URL` field. Never log or commit it. Database expiry: **2027-01-05 07:49:54 UTC**; export before that date.
5. Configure the production environment variables in the table below, including `DJANGO_SETTINGS_MODULE=bcsocial.settings_production`, a newly generated secret, Google OAuth credentials, and exact hostname/origin. Internal database SSL mode is `disable` as in the existing Render configuration. Keep `BC_SOCIAL_DEV_LOGIN` absent.
6. Deploy. Startup performs deployment checks, obtains the PostgreSQL migration lock, applies migrations, and starts Gunicorn only on success. Wait for **Live**; inspect startup logs and verify `/healthz/`, sign-in, static files, and upload persistence. Configure Google's callback for the actual assigned HTTPS hostname using the OAuth section below.

The connected Render tool cannot create an image-backed service or registry credentials. Those operations require your authenticated dashboard or a personally authorized Render API credential; this does not require a professor's GitHub permission.

### Automatic updates from official main (local Mac)

The local worker in `scripts/auto-deploy.py` checks official `CSCI3356-Fall2026/AARDVARK` **main every 2 minutes** through a user LaunchAgent. It uses an isolated local Git cache and temporary release checkout; it never changes your normal checkout or pushes any Git branch. Feature-branch pushes are released after they are merged into main. Deployment configuration is merged from `deployment/render` for each release.

Run `.venv/bin/python scripts/setup-auto-deploy.py` in Terminal once. Supply a personal **classic GitHub publishing token with write:packages and read:packages** at the hidden prompt. The existing authorized Render key is reused if available; otherwise another hidden prompt requests it. Credentials are stored only in `~/.config/bc-social-auto-deploy/credentials.json` with permissions 600, inside a directory with permissions 700. They never enter Git, image builds, or application environment variables. Keep them valid; update them locally if revoked/expired.

The Mac must be **logged in, awake, connected to the internet, and running Docker/Colima**. No cloud runner, GitHub Actions, billing, source mirror, or organization app installation is involved. Updates resume after the Mac wakes. The worker builds linux/amd64, runs Django checks, migration consistency checks and the release tests in an isolated container with no production credentials, verifies private image visibility, then triggers and monitors a Free Ohio Render deploy and checks `/healthz/`. It preserves production environment variables and data.

Installation was verified on this Mac: the LaunchAgent is loaded, checks every 120 seconds, and idle cycles exit successfully. Eight safety tests cover isolated merges, failure gates, migration review, service restrictions, credential permissions and Django initialization. A real private source fetch and the complete container test/publish/deploy path were also verified; no new teammate main push has occurred during setup.

**Review gates:** merge conflicts, failed checks/tests, and **any migration-file change since the last deployed source commit** pause that revision. New schema/data migrations require review and a manual release before the worker's baseline can be advanced to the verified live commit. `--retry` alone does not bypass migration review. Resolve conflicts in `deployment/render` normally and push the reviewed fix; no teammate implementation is automatically discarded. Network/build failures back off for 30 minutes. The worker will not publish a build if main changed again during testing or overwrite a live image changed by another deployment during its build.

Installed files are under `~/.local/share/bc-social-auto-deploy`; status and failures appear in its private `worker.log`. The installed worker is a reviewed copy, so changes to worker code require an explicit local reinstall. Source `deployment/render` changes alone do not trigger deployment; main is the release trigger.

```bash
# Status and private logs
launchctl print gui/$(id -u)/edu.bc.bcsocial.autodeploy
tail -n 40 ~/.local/share/bc-social-auto-deploy/worker.log
# After reviewing/fixing a paused release, retry using the local worker:
.venv/bin/python ~/.local/share/bc-social-auto-deploy/auto-deploy.py --config ~/.config/bc-social-auto-deploy/config.json --retry
# Disable local automatic deployments (does not stop the website):
launchctl bootout gui/$(id -u) ~/Library/LaunchAgents/edu.bc.bcsocial.autodeploy.plist
```

The service itself remains image-backed with Render auto-deploy OFF. The local worker is what triggers new image deploys. The first installation anchors its baseline to the source commit of the image actually deployed, rather than marking newly fetched changes as already live.

### Repeatable teammate updates and redeployment

The official organization repository remains the source of truth. Deployment-specific commits stay on `deployment/render`; merge team changes into it instead of resetting the branch.

```bash
git switch deployment/render
git status --short
git fetch origin --prune
git log --oneline HEAD..origin/main
# Start with a clean tracked tree. Review changes and resolve conflicts carefully.
git merge --no-commit --no-ff origin/main
.venv/bin/python manage.py check
.venv/bin/python manage.py makemigrations --check --dry-run
.venv/bin/python manage.py test
# Review the merge and commit it, then:
bash scripts/build-image.sh
.venv/bin/python scripts/publish-image.py
```

For each release, set the Render service's image to the new digest and deploy manually, or use `.venv/bin/python scripts/redeploy-image.py SERVICE_ID IMAGE_DIGEST` with your personal Render API key at its hidden prompt. The helper refuses non-Free/non-Ohio services, checks the personal image namespace, and monitors until Live. It never modifies environment variables or database resources. Retain existing `SECRET_KEY`, DATABASE_URL, OAuth credentials, and PostgreSQL records. Migrations are additive release steps, not a database reset. Before applying destructive teammate migrations, review them and export the database separately. Rollback redeploys an old image; it does not reverse database migrations or data writes.

## Optional Git-backed deployment: GitHub authorization

Render must have permission to clone the repository and read `deployment/render`.

1. Sign into Render and open Account Settings / Git Deployment Credentials / connected Git accounts (labels may vary).
2. Connect GitHub and authorize the Render GitHub application for `CSCI3356-Fall2026/AARDVARK`. If the organization restricts app installation, request its owner's approval. Authorize only the necessary repository.
3. Verify the deployment branch is visible to Render. A Blueprint error saying the repository/branch/file could not be accessed means authorization is missing; it does not justify making the repository public.

## 2. Blueprint or dashboard creation

Use ONE workflow to avoid duplicate resources.

**Blueprint:** New → Blueprint → repository above → branch `deployment/render` → `render.yaml`. Review that web and database plans both say Free, Ohio. Disable Blueprint auto-sync. Supply Google credentials and host/origin values through Render's secret UI. SECRET_KEY is generated and DATABASE_URL is linked automatically. Do not approve any paid plan or payment prompt.

**Manual dashboard:**

1. New → PostgreSQL → `bc-social-db`, database `bc_social_db`, user `bc_social_db_user`, Ohio, Free. Record expiry. Do not delete an existing free database to make room. Restrict external database access; same-workspace/region service uses its internal URL.
2. New → Web Service → repository → `deployment/render` → Python → Ohio → Free. Root directory blank; Auto Deploy OFF.
3. Build: `bash build.sh`. Start: `bash start.sh`. Health: `/healthz/`. Leave pre-deploy blank (unsupported on Free).
4. Add the environment below. The real `onrender.com` hostname becomes the public application address; no custom domain purchase is needed.

## 3. Environment variables

Store values only in Render's environment/secret controls. Never paste them in chat or commit them.

| Name | Value |
| --- | --- |
| PYTHON_VERSION | 3.12.12 |
| DJANGO_SETTINGS_MODULE | bcsocial.settings_production |
| SECRET_KEY | A new random production-only value of at least 50 characters, generated by Render |
| DATABASE_URL | Render PostgreSQL internal URL / Blueprint fromDatabase reference |
| DATABASE_SSLMODE | require |
| ALLOWED_HOSTS | Exact production hostname, no scheme, comma-separated if needed |
| CSRF_TRUSTED_ORIGINS | Exact HTTPS origin, comma-separated if needed |
| GOOGLE_CLIENT_ID | Team Google Web Application client ID |
| GOOGLE_CLIENT_SECRET | Its secret |
| BC_SOCIAL_DEV_LOGIN | 0 (forced disabled by production settings anyway) |
| WEB_CONCURRENCY | 1 |
| SECURE_HSTS_SECONDS | 3600 initially |

Render's RENDER_EXTERNAL_HOSTNAME is also recognized automatically for hosts/origins. No AWS, R2, Cloudflare, or Cloudinary credentials are used. Do not remove other service environment values without checking their purpose.

## 4. Google OAuth: user authorization required

In the team's Google Cloud project, edit the existing OAuth **Web application** client:

- Authorized origin: `https://<actual-service>.onrender.com`.
- Authorized redirect URI: `https://<actual-service>.onrender.com/accounts/google/login/callback/`.

Use the exact actual hostname, scheme and trailing slash. Preserve teammates' local callbacks. If the OAuth audience is External and in Testing, add all 5–10 real BC accounts as test users. If campus-wide availability is intended, the owner must configure the appropriate consent-screen publishing/organization access. The agent cannot edit Google Cloud without account access.

The existing adapter still enforces verified email, exact bc.edu domain, and Google hd=bc.edu claim. Production uses only Google-backed sessions; passwords, fake local accounts, and `/dev/login/` are disabled. Google-authenticated staff retain normal permission checks. Do not add a password bypass to get into admin.

## 5. Build, migrations and startup

`build.sh` installs requirements and runs collectstatic with WhiteNoise's compressed manifest backend. Do not run migrations in the build stage.

`start.sh` runs production security checks, then `python manage.py deploy_migrate`, then `exec gunicorn bcsocial.wsgi:application --config gunicorn.conf.py`. The migration command obtains a PostgreSQL session advisory lock, waits up to 120 seconds for another startup migrator, applies pending reviewed migrations, and releases the lock. Failure stops startup before Gunicorn serves requests. Repeated cold starts skip already-applied migrations normally.

Keep releases manual and migrations backward-compatible: a prior instance may still be serving while the next migrates. The lock only serializes processes following this command. A code rollback does not undo schema/data migrations. Never flush/reset the database or run makemigrations on a deployed instance.

Free services have no dashboard Shell/SSH/one-off jobs. Inspect migration logs and redeploy to rerun startup. For a separately authorized export, use a trusted local pg_dump client and temporary IP-restricted external database access with TLS. Keep the exported file encrypted and out of Git, then remove external access again. Export includes photos; do it before the database expires.

## 6. Verification

1. Build logs show install → collectstatic; startup logs show checks → migrations → Gunicorn; `/healthz/` returns 200 after a real DB SELECT 1. Health failure returns generic 503. It does not inspect every media object.
2. HTTP redirects to HTTPS. Secure cookies, no-sniff, DENY framing and same-origin referrer policy are configured. HSTS subdomain/preload policies remain deliberately off, with only W005/W021 silenced.
3. `/dev/login/` returns 404 on HTTPS, even if an environment flag is mistakenly enabled. Real BC Google login works; non-BC Google login is rejected.
4. Upload profile, Marketplace and event photos. Refresh and redeploy: they persist because bytes are in PostgreSQL. Recrop an existing event original and verify both crop and original remain available.
5. Test accepted-connection gating, notification/read counters, Marketplace listing linkage, Club/Community/Group access, message deletion/reactions, Events/RSVPs, Campus Hunt, Clubs, Communities, News and Lost & Found.
6. Test small-screen layouts and static/map assets. No visual redesign is part of this storage change.

Reference-layout release verification passed 193 tests with SQLite (including six excluded local-login tests), then all 187 release tests inside the linux/amd64 container against disposable PostgreSQL 17 with external news refresh disabled. The production image passed deployment checks, real migrations, health, static assets, non-root execution, and database-backed image retrieval after a container restart. Hosted startup and public checks passed as recorded above; real Google sign-in and authenticated hosted uploads still require verification after OAuth callback authorization. No paid resource or media-storage subscription is necessary.

## 7. Redeployments and troubleshooting

After review/publishing on deployment/render, Render → Manual Deploy → Deploy latest commit. Auto Deploy and Blueprint auto-sync remain off. Database photos and records persist across deploys but NOT beyond database expiration/deletion. No separate media filesystem is used.

| Problem | Action |
| --- | --- |
| Render cannot access repo/branch | Authorize GitHub repository access; keep repo privacy unchanged |
| Missing environment variable | Add the real value in Render; production fails closed |
| OAuth redirect_uri_mismatch | Configure exact production callback in the team Google Web client |
| CSRF/DisallowedHost | Exact HTTPS origin and hostname, forwarded HTTPS protocol |
| First request slow | Free service cold start; wait about a minute |
| Startup migration lock timeout | Inspect logs for an overlapping migration; wait and manually redeploy |
| Health 503 | Database availability, expiry, internal URL, TLS and migration logs |
| Image 404 after old page sits open | Signed URL expired; refresh the page |
| Upload limit | Choose a smaller image / remove unused photos; storage has a 200 MB demo cap |
| Photos lost after DB expiry | Restore an approved pre-expiry export to another reviewed free DB; a redeploy cannot recover deleted data |
| News stale | Best-effort request-triggered refresh is disabled in production; run fetch_news only through an approved trusted-local procedure with remote DB access, not a paid cron |

## Release exclusions

Do not commit `.env`, test credentials, SQLite databases, media directories, local development login files or command. They remain ignored/local. All changes for this no-billing deployment go only to deployment/render; main is unchanged.

## Provisioning progress

Created the authorized **Free PostgreSQL 17** instance `bc-social-db` in Ohio (My Workspace), with external access disabled. Database/user names in render.yaml match this actual instance. Database expiry is January 5, 2027 at 07:49 UTC. When connecting this Blueprint, adopt the existing instance; do not create a second database. Render still needs GitHub authorization for the private repository before it can clone deployment/render. No web service is live yet.
