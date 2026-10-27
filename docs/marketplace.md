# Marketplace

Built on AARDVARK shared commit `0f276b7` (including Google OAuth, profiles, and connection models) in `feature/marketplace`. The existing BC-only Google authentication adapter, credentials, sidebar, and core stylesheet are unchanged. The new app uses the existing user model and database configuration.

## Run locally

From the repository, activate your existing environment and install the dependencies:

```sh
source .venv/bin/activate
python -m pip install -r requirements.txt
python manage.py migrate
python manage.py check
python manage.py makemigrations --check --dry-run
python manage.py test
python manage.py runserver
```

Pillow is already included in the shared requirements; no dependencies were added. The migration is `marketplace/0001_initial.py`, dependent on the configured user model. `migrate` also applies any outstanding team authentication migrations. No sample users, listings, uploads, database, or credentials are bundled.

Use the team's existing Google OAuth setup and sign in with a verified `@bc.edu` Google account. No new login system is provided. The adapter still enforces verified email, exact domain, and Google hosted-domain claims. OAuth must already be configured locally; this change does not write `.env` or alter credentials.

Open `/marketplace/`, then **New Listing**. Post a listing with or without a photo. Use **My Listings** to edit, mark sold, or delete it. Use a second signed-in BC account in a separate browser profile to test **Contact Seller** and messaging. Messages appear at `/messages/marketplace/`. Refresh a conversation to see messages sent from the other browser; this is ordinary Django rendering, not real-time chat.

The Home feed now displays the newest available listing and links to that listing's details. When there are no available listings, it omits the Marketplace preview rather than showing a fake product.

## Data

- `Listing`: required title, description, nonnegative decimal price, category; optional image; seller FK to `settings.AUTH_USER_MODEL`; created/updated timestamps; Available/Sold status. The database also enforces nonnegative price and valid status.
- `MarketplaceConversation`: listing FK plus buyer and seller user FKs. A database uniqueness constraint on listing/buyer prevents duplicate threads, and a constraint disallows identical participants. Title/price snapshots retain context if the listing is removed. The listing FK uses `SET_NULL`, so a listing deletion does not delete conversations.
- `MarketplaceMessage`: conversation FK, sender FK, text, and created timestamp. The service checks participant membership before saving.

Only the seller can edit, delete, or mark a listing sold. Those checks run in Django views. A form cannot assign seller or status from supplied POST fields. All mutations use POST and CSRF protection. Delete requires a separate confirmation page; GET does not mutate records. Authenticated users cannot inspect or post to a thread unless they are its buyer or seller.

Sold items disappear from default browsing but remain in the owner's list, details, and existing conversations. New buyers cannot start threads for sold items. Existing participants can continue coordinating pickup. Sold status is not reverted by an overlapping edit request.

## Routes and filtering

| URL | Purpose |
| --- | --- |
| `/marketplace/` | Available listings; search, filters, sort, pagination |
| `/marketplace/new/` | Create listing |
| `/marketplace/mine/` | Your available and sold listings |
| `/marketplace/<id>/` | Unique listing details |
| `/marketplace/<id>/edit/` | Seller-only edit |
| `/marketplace/<id>/delete/` | Seller-only confirmation and POST delete |
| `/marketplace/<id>/sold/` | Seller-only POST status change |
| `/marketplace/<id>/contact/` | POST create/reopen listing conversation |
| `/marketplace/conversations/<id>/` | Participant-only conversation and POST message |
| `/messages/marketplace/` | Current user's Marketplace inbox |

Browse query parameters are `q`, `category`, `min_price`, `max_price`, `sort`, and `page`. Search matches title and description. Sort values are `newest`, `oldest`, `price_asc`, and `price_desc`. Price bounds are inclusive. Invalid filters display errors instead of silently ignoring them. There are 12 listings per page; pagination preserves filters.

## Messaging teammate integration boundary

At the inspected shared commit, `frontend/views.py` and `frontend/templates/messaging/` contained static DM/club/Marketplace examples, with no functional conversation model or messaging API to reuse.

This implementation therefore adds only listing-specific messaging inside the Marketplace app. It does not introduce a general messaging app, connection requirement, DM model, club chat, polling, or WebSockets. Individual and Club messaging screens remain untouched. The existing `messaging:marketplace` route now points to the real Marketplace inbox, replacing the placeholder conversation.

`marketplace/messaging.py` is the integration boundary:

- `contact_listing(listing_id=..., buyer=...)` validates the participants/availability and returns the single listing/buyer thread.
- `conversations_for(user)` returns only the user's threads, with listing and participant context.
- `send_message(conversation=..., sender=..., body=...)` validates membership and content before persistence.

Marketplace messaging works now. When the shared messaging app is ready, coordinate replacing these operations with that app's API and migrating existing records/constraints. Do not run two competing Marketplace thread stores. Preserve listing associations, unique buyer/listing identity, access checks, and deleted-listing snapshots during that handoff.

## Uploads and UI

JPEG, PNG, and WebP files up to 5 MB and 20 megapixels are accepted. Django/Pillow validate actual image contents; uploads are re-encoded without metadata and stored under generated filenames. A text placeholder appears when no image is supplied. Replaced/cleared/deleted listing photos are removed after successful commits when no listing still references them.

Local uploads use `MEDIA_ROOT = BASE_DIR / "media"` and `/media/`; Django serves them only in DEBUG. Uploaded photos are ordinary public media URLs, not private conversation attachments. For deployment, configure a separate media-serving/storage setup as appropriate. Uploads and SQLite databases are ignored by Git.

The original card grid, maroon/gold palette, sidebar, and two-column listing preview are retained. Feature CSS lives in `marketplace/static/marketplace/css/marketplace.css`. The only added JavaScript is a small listing preview using textContent and temporary object URLs. No JavaScript persistence or new frontend dependency is used. Forms still save correctly with JavaScript disabled; the live preview requires JavaScript.

## Verification

The full suite includes the existing OAuth/frontend tests and Marketplace tests for forms, uploads, database constraints, search/filter/sort, pagination, details, ownership, CSRF, authentication, message permissions, duplicate threads, sale/deletion retention, file cleanup, and Home previews.

An isolated browser pass used disposable users and data to exercise posting an image, live preview, editing, filtering, seller contact, replies, repeated contact, unauthorized access, sold/deleted threads, and desktop/mobile layouts. No local OAuth credentials or project database were used for that pass.

## AARDVARK integration verification

Integrated on `feature/marketplace` from `origin/main` at `0f276b7`, preserving the shared accounts/profile routes, admin route, connection models, requirements, and README. `manage.py check` and `makemigrations --check --dry-run` pass. All 33 Marketplace tests pass; the full suite passes 39 of 40 tests. The remaining `test_profile_shows_signed_in_student` failure also reproduces on unchanged `origin/main`: the accounts view supplies the sample identity. This existing profile issue is outside the Marketplace change.

Verification used the isolated Django 5.2.17 / Pillow 12.3.0 environment from the original Marketplace implementation. The shared repository pins Pillow 13.0.0; its requirements were preserved and that exact dependency set was not reinstalled for this transfer. The earlier browser pass covered the original Marketplace implementation; the AARDVARK transfer was verified with the Django tests, including page rendering, static asset resolution, and local links.
