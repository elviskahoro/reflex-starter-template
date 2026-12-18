# Authentication (WorkOS AuthKit)

The starter signs users in with [WorkOS AuthKit](https://workos.com/docs/authkit): a hosted login page, a sealed session cookie, and server-side
verification in Python. There is no frontend SDK. Free up to 1M monthly active users.

## Set up (5 minutes)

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

## Bombadil

`bombadil/run.sh account` explores `/account` signed out (no keys needed) and checks that the sign-in button shows and no identity leaks. The `/auth/*` routes live in `app.py`, so the check does not click Sign in.
