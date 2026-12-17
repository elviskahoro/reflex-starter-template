# Railway Deployment Guide

This Reflex app is configured for deployment on Railway using Docker.

## Quick Start

### 1. Connect Your Repository to Railway

1. Go to [railway.app](https://railway.app)
2. Create a new project
3. Click "Deploy from GitHub" and authorize Railway
4. Select this repository
5. Railway will automatically detect the Dockerfile and deploy

### 2. Configure Environment Variables (if needed)

In Railway's dashboard under your project:
- Go to Variables
- Add any required environment variables for your Reflex app
- Common variables:
  - `REFLEX_ENV=prod` (usually handled automatically)
  - Any API keys or secrets your app needs

### 3. Monitor Deployment

- Railway will automatically build and deploy from the Dockerfile
- Check the Deployment tab in Railway to see logs
- Your app will be assigned a public URL automatically

## How It Works

- **Dockerfile**: Builds a minimal Python 3.11 image with your dependencies
  - Installs dependencies using `uv` (fast, lockfile-based)
  - Pre-builds the Reflex frontend during image build
  - Runs Reflex in production mode on port 3000

- **.railway/railway.ts**: Railway infrastructure-as-code (replaces deprecated railway.toml)
  - Configures the Dockerfile build, restart policy, draining, and healthcheck

## Troubleshooting

### Frontend dependency guard failures

`tests/test_frontend_dependencies.py` (pytest) and `scripts/check_frontend.py`
(`frontend-deps` RWX task, needs bun) fail when a page imports a JS package
that `reflex.lock/package.json` does not declare, or when a build rewrites
`reflex.lock`. Fix: run `uv run reflex export --frontend-only`, commit the
updated `reflex.lock` (no trailing newline in `package.json`), or stop
importing the package. Upstream Reflex components can add packages you never
typed, so inspect the compiled page, not just your source.

The test uses private Reflex attributes (`_pages`, `_unevaluated_pages`,
`_compile_page`, `_get_all_imports`); re-verify them when bumping Reflex.

### Port Issues

Railway automatically sets the `PORT` environment variable. The Dockerfile exposes port 3000 and the app listens on `$PORT`.

### Build Failures

Check Railway logs for details. Common issues:
- Missing dependencies: Update `pyproject.toml`
- Python version mismatch: Ensure Python 3.11+
- Memory limits: Railway free tier has limited memory; may need to upgrade for large builds

### Out of Memory (OOM) Errors

Railway free tier has ~512MB RAM, which may be insufficient for building Reflex apps.

**Solutions:**
1. **Upgrade Railway plan** — Switch to a paid plan with 1GB+ RAM (recommended)
2. **Use a lighter image** — The Dockerfile uses Python 3.11-slim and defers builds to runtime
3. **Monitor usage** — Check Railway dashboard → Metrics to see actual memory usage

The app should stabilize once deployed, as the initial build uses the most memory.

### App Not Starting

- Check Railway logs for startup errors
- Ensure environment variables are set if required
- Verify Reflex build completes successfully (first startup may take 1-2 minutes)

## Local Testing

To test the Docker build locally:

```bash
docker build -t reflex-app .
docker run -p 3000:3000 reflex-app
```

Then visit `http://localhost:3000`

## Backend URL (`REFLEX_API_URL`)

Same rule as Modal (see `deploy/modal/README.md`, "Backend URL"): Reflex bakes
`localhost:8000` into the export, and the browser client rewrites it to the page's host
(https, no port) when the backend is on the same https origin. Railway serves both from
Caddy on one origin, so no variable is needed. Set `REFLEX_API_URL` at export time only
when the backend is on a different origin or the page is not https. Vercel
(`scripts/vercel_build.py`) sets it per deployment as an explicit safeguard.

Cloudflare Containers: see `deploy/cloudflare/README.md`.
