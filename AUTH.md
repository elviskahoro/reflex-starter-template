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

### Clerk traps

- Use `@clerk/react` (Core 3). `@clerk/clerk-react` (Core 2) is refused by apps created after Core 3 with "outdated version of Clerk"; `SignedIn`/`SignedOut` became `<Show when="signed-in">`. Server-side tests will not catch this: open the sign-in modal in a real browser.
- Clerk has no Reflex integration; `web/components/auth/clerk_react.py` is a hand-written wrapper and needs updating across Clerk majors.
- The session JWT lives 60 s; verify on every handshake rather than caching identity.
- Organization claims (`org_id`) appear in the session only when an organization is active.
- Production instances require a domain you own. Dev instances do not enforce paid-plan gates, so free-plan limits are not exercised until production.
- `jwt_templates.create` in the Python SDK drops custom `claims`; use the REST API.
- M2M tokens create fine but `verify` returned 404 in our tests, and a revoked API key still verified for 10+ seconds. Do not rely on either for agent credentials without re-testing.

## Bombadil

With the default provider (`AUTH_PROVIDER=workos`), `bombadil/run.sh account` explores `/account` signed out (no keys needed) and checks that the sign-in button shows and no identity leaks. The `/auth/*` routes live in `app.py`, so the check does not click Sign in.
