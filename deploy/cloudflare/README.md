# Deploying to Cloudflare Containers

Runs the repo `Dockerfile` (Caddy + Reflex backend, port 3000) as a Cloudflare Container,
fronted by a Worker (`src/worker.js`) that routes all traffic to one instance.

```bash
cd deploy/cloudflare
npm install
export CLOUDFLARE_API_TOKEN=...   # never print it
npx wrangler deploy               # builds the image: needs Docker running
curl https://reflex-starter.<subdomain>.workers.dev/ping   # -> pong
```

Validate without Docker: `npx wrangler deploy --dry-run --containers-rollout=none --outdir .wrangler/dry`.

## Caveats

- One instance only (`max_instances: 1`, fixed DO id): Reflex keeps visitor state in-process.
- State is lost when the container sleeps (`sleepAfter`, 10m) or restarts. There is no
  Modal-Dict equivalent here.
- Cold start takes several seconds.
- Custom domains: add a route/custom domain to the Worker in `wrangler.jsonc`.

## Alternative: formae

`forma.pkl` declares the same Worker and container with the formae Cloudflare plugin (steps in its header). The image still needs `wrangler containers push`. Untested until the plugin PR is released.

Verified end to end (RWX, plugin from PR #27): apply created the Worker and container, `/ping` on workers.dev returned `pong`, and `formae destroy` removed both. Remaining gaps: no published plugin schema package to put in a `PklProject` yet, and the image build/push stays on `wrangler`.
