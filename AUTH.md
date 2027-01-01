# Authentication (WorkOS AuthKit or Clerk)

The starter signs users in with [WorkOS AuthKit](https://workos.com/docs/authkit): a hosted login page, a sealed session cookie, and server-side
verification in Python. There is no frontend SDK. Free up to 1M monthly active users.

## Choose a provider

Set `AUTH_PROVIDER` before `reflex run` or `reflex export` (the Clerk frontend is baked into the export): `workos` (default) or `clerk`.
An unknown value fails at import. Both expose the same `Identity`, `identity_from_cookie_header` and `routes` from `web.components.auth`.

| | WorkOS AuthKit (default) | Clerk |
| --- | --- | --- |
| Sign-in UI | hosted page, we own 4 routes | React components from clerk-js |
| Frontend dependency | none | `@clerk/react` (Core 3) + clerk-js from Clerk's CDN |
| Server verification | sealed cookie, about 0.1 s | JWT + `users.get`, about 0.5 s |
| Free tier | 1M MAU | 50k retained users |
| Agent credentials | M2M, user tokens, immediate key revocation, agent audit logs | actor tokens, REST JWT claims; M2M verify and API-key revoke did not work in our tests |
| Custom domain | $99/month | included, required for production |

Evidence behind this table is in the bristol-ventures comparison notes; rerun the checks for your own instance before relying on it.

## Set up WorkOS (5 minutes)

1. Create a WorkOS account and use the **staging** environment. Copy the API key and client id.
2. In the dashboard, register for **Redirects**: `http://localhost:8000/auth/callback` (and your deployed origin + `/auth/callback`),
   and for **Sign-out redirect**: `http://localhost:8000/logged-out` (and your deployed origin + `/logged-out`). Unregistered URIs fail silently.
3. In production also set `WORKOS_REDIRECT_URI`, so redirect origins never come from the request `Host` header.
4. `cp .env.example .env` and fill in the three values. `WORKOS_COOKIE_PASSWORD` must be a Fernet key (command in `.env.example`); an arbitrary string fails.
5. Run the app and open `/account`.

## How it works

- `web/components/auth/session.py`: `Identity`, `identity_from_cookie_header` (reads the `wos-session` cookie from the websocket handshake), login/callback/logout helpers.
- `app.py`: adds `/auth/login`, `/auth/callback`, `/auth/logout` to the Vercel entrypoint. Plain `reflex run` returns 404 for `/auth/*`;
  use the Vercel entrypoint (or deploy) to test the full flow.
- `web/pages/account/`: sign-in/out buttons and a "Load server-verified identity" action.

## Traps (all hit while building this)

- Reflex's client router swallows `<a href="/auth/...">` (404). Navigate with `rx.call_script("window.location.assign('/auth/login')")`.
- Sign-out must end the hosted AuthKit session (`get_logout_url(session_id, return_to=...)`); clearing only the cookie leaves the user signed in.
- `authenticate_with_session_cookie(...).user` is a dict, not an object.
- The Python SDK silently ignores wrong-typed arguments: pass `PasswordPlaintext(password=...)` and `RoleSingle(role_slug=...)`, not plain strings or dicts.
- Staging blocks `@example.com` addresses (SSO required); use another domain in tests.
- Unverified password users cannot sign in (`email_verification_required`); GitHub sign-ins can arrive with an unverified email.

## For agents (machine credentials)

- **M2M:** create an M2M application and client secret (`client.connect.create_m2m_application`, `create_application_client_secret`), then request a token with
  `grant_type=client_credentials` at `https://<authkit-domain>/oauth2/token` (the AuthKit domain is the host of `verification_uri` from
  `POST /user_management/authorize/device`). Verify the JWT offline against `https://api.workos.com/sso/jwks/<client_id>`. Scopes must exist as environment permissions first.
- **On behalf of a user:** `client.client_api.create_token(organization_id=..., user_id=...)` returns an offline-verifiable user and org scoped JWT.
- **Audit agent actions:** register an action schema, then write events with `actor.type="agent"` and metadata such as `on_behalf_of`.
- **Revocation:** deleting an org API key takes effect immediately.

## Tests

`uv run pytest tests/test_auth.py` (offline, no keys needed).

## Set up Clerk

1. Create a Clerk application and copy the publishable and secret keys. `AUTH_PROVIDER=clerk`, `CLERK_SECRET_KEY`, `CLERK_PUBLISHABLE_KEY`.
2. Optional: `CLERK_AUTHORIZED_PARTIES` (comma-separated origins) to pin the token's `azp`.
3. Run the app and open `/account`. Sign-in is Clerk's modal; the "Load server-verified identity" button verifies the `__session` cookie on the server.
4. Deploys: `CLERK_PUBLISHABLE_KEY` is a **build-time** value (public by design; `reflex export` bakes the account page's Clerk branch from it) and `CLERK_SECRET_KEY` is **runtime-only** (Modal secret / server env; it must never be in the export build env). Both Modal variants in `deploy/modal/` inline the publishable key (and `AUTH_PROVIDER`) into the export layer's shell env — see the traps below. Keep `CLERK_SECRET_KEY` out of every image-build and CI-export env.

### Clerk traps

- Use `@clerk/react` (Core 3). `@clerk/clerk-react` (Core 2) is refused by apps created after Core 3 with "outdated version of Clerk"; `SignedIn`/`SignedOut` became `<Show when="signed-in">`. Server-side tests will not catch this: open the sign-in modal in a real browser.
- Clerk has no Reflex integration; `web/components/auth/clerk_react.py` is a hand-written wrapper and needs updating across Clerk majors.
- The session JWT lives 60 s; verify on every handshake rather than caching identity.
- Organization claims (`org_id`) appear in the session only when an organization is active.
- Production instances require a domain you own. Dev instances do not enforce paid-plan gates, so free-plan limits are not exercised until production.
- `jwt_templates.create` in the Python SDK drops custom `claims`; use the REST API.
- The publishable key must be in the **export layer's own shell environment**. `page()` runs at `reflex export` (image build) time, so the gate is the publishable key alone; the secret key is read again at runtime. Modal's image-level `.env()` lands after the export layer and is invisible to the build, and `run_commands(env=)` did not reach it either (verified in deploy logs) — inline `export CLERK_PUBLISHABLE_KEY=<value>` in the command (also keys the layer cache on the value). Both Modal variants here do this; a key set only in the runtime secret bakes the "not configured" branch forever.
- CI must compile the Clerk branch deterministically: `.rwx/frontend.yml` sets `AUTH_PROVIDER=clerk` plus well-formed dummy keys (`pk_test_` encodes `clerk.example.com$`). Without them the drift check exports the WorkOS branch and commits a `reflex.lock` with no `@clerk/react` — the first real Clerk export then drifts. The dummies never reach a deploy.
- Commit `reflex.lock/package.json` in exactly the form the build writes: the drift check compares lockfile text byte-for-byte, so reformatting it (pretty-printing a minified file, or vice versa — both seen in the wild) fails drift with the JSON content unchanged. Regenerate with `scripts/check_frontend.py` under the pinned bun and commit its output as-is.
- A missing `CLERK_SECRET_KEY` at runtime fails closed (signed out), never raises — a misconfigured deployment renders signed-out instead of crashing page load.
- Clerk webhooks: capture them through an intermediary that retains payloads for replay (e.g. Hookdeck in front of your endpoint, signed), and log only the event `type` and object id. Payloads carry email addresses and metadata; never log bodies, and don't create tickets from them.
- M2M tokens create fine but `verify` returned 404 in our tests, and a revoked API key still verified for 10+ seconds. Do not rely on either for agent credentials without re-testing.

## Bombadil

With the default provider (`AUTH_PROVIDER=workos`), `bombadil/run.sh account` explores `/account` signed out (no keys needed) and checks that the sign-in button shows and no identity leaks. The `/auth/*` routes live in `app.py`, so the check does not click Sign in.
