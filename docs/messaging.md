# Private messaging

General one-to-one messaging lives in `messaging/`. Marketplace models, messages, and contact-seller flows remain separate and unchanged. The Messages dock opens `/messages/`; the sidebar links to the existing Marketplace inbox.

## Run and test

```sh
source .venv/bin/activate
python manage.py migrate
python manage.py check
python manage.py test
python manage.py runserver
```

Sign in with the existing BC Google login and complete your profile. In Messages, search by name or username and select Message. Student profile pages at `/profile/<user_id>/` also offer Message. Use two signed-in browser profiles to check delivery and unread indicators. No OAuth settings or new dependencies are required.

## Data and permissions

`messaging/0001_initial.py` creates Conversation and Message. Conversations store a canonical ordered user pair with a unique constraint and a distinct-participant check. Messages reference the thread and the existing user model. A client UUID uniquely identifies each sender's submission within a thread, so retrying a request does not create duplicate messages.

History, send, and read views look up the conversation through the authenticated user's membership. Mutations require POST and CSRF. The sender comes from the session. Messages are stripped and limited to 5,000 characters. Templates escape text; browser updates use textContent. Student search returns names, photo URLs, and profile links, not email addresses or authentication data.

Read state is a monotonic message-ID watermark per participant. A visible, focused conversation acknowledges displayed messages when scrolled to the bottom. History GETs do not mark messages read, and acknowledgements are checked against the thread. The dock counts unread conversations across direct and existing Marketplace messaging.

## Browser behavior

The active Messages page polls every four seconds; other pages update the dock every ten seconds. Hidden pages pause polling. This is ordinary authenticated Django HTTP, not WebSockets. Sending uses fetch; Enter sends and Shift+Enter inserts a newline. Failed requests preserve the draft and submission ID for retry. Polls do not replace the composer or scroll readers away from older messages. A New messages button jumps to the newest messages. Earlier history loads in batches of 50; incoming history is fetched in bounded batches of 100.

The existing club-chat prototype is unchanged and is not a new group messaging implementation. General messaging supports text only. Desktop, tablet, and mobile share the existing BC Social styling, with a list-first mobile view and Back navigation.


## Unified conversation interface

All, Direct, Marketplace, Clubs, and Groups tabs share the same Messages sidebar, history, composer, polling, and message actions. Marketplace's existing URLs render the shared interface; original Marketplace conversation/message rows and listing references are retained. A one-to-one bridge imports legacy messages with their original timestamps and mirrors new Marketplace sends back to legacy records. Imports are idempotent. Deleted-for-everyone legacy text becomes a deletion placeholder. No database reset or destructive data migration is used.

Migration `0002_membership_reaction_and_more` adds conversation kinds and club/community/Marketplace links, private-group memberships and administrators, per-member read watermarks, soft deletion, per-user hidden messages, and one reaction per user/message. Direct canonical-pair uniqueness remains enforced. Club and community access is checked against their existing memberships or manager on every request; leaving or being removed immediately revokes access. Private groups are created from Messages; their administrators manage members and administrators. Club/community membership management stays on the existing feature pages.

Search displays each matching student once. Existing direct chats open directly; new chats are started with CSRF-protected POST and canonical-pair deduplication. Conversation previews and All ordering use the latest visible message. Delete for me hides the message only for the requester; Delete for everyone requires the sender and leaves a placeholder. Reactions toggle or change the user's reaction. Polling refreshes already-loaded message state as well as appending new messages, so deletions and reactions synchronize without a refresh. The small composer picker inserts emoji at the cursor without sending.

Verification: 163 Django tests pass, including membership revocation, group admin permissions, Marketplace preservation, tab filters, search deduplication, reaction changes/counts, deletion access and persistence. Two-user Chrome checks cover all conversation kinds, reaction/deletion synchronization, cursor emoji insertion, and desktop/mobile layouts. Existing OAuth, Events, Marketplace, Clubs, Communities, and other tests remain in the full suite.
