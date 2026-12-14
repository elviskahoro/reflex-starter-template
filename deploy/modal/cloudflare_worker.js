// Cloudflare Worker that puts your own domain in front of the Modal proxy
// (modal_app_proxy.py) without Modal's Team plan. See deploy/modal/README.md.
// Set ORIGIN to the proxy's *.modal.run host (no scheme, no path).
const ORIGIN = "YOUR-WORKSPACE--YOUR-APP-proxy.us-east.modal.run";

export default {
  async fetch(request) {
    const url = new URL(request.url);
    url.hostname = ORIGIN;
    url.port = "";
    // fetch() sets Host to ORIGIN, which Modal needs. Websocket upgrades pass through.
    return fetch(new Request(url, request));
  },
};
