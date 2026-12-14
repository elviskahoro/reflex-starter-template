"""Deploy the Modal proxy and put a Cloudflare domain in front of it.

Run from anywhere (needs the Modal client and Modal tokens in the environment):

    uv run --with "modal[api-proxy-support]" python \
        deploy/modal/deploy_cloudflare_front.py app.example.com

Steps, all safe to re-run: deploy ``modal_app_proxy.py``; point a proxied CNAME for
HOST at the proxy's ``*.modal.run`` host; upload ``cloudflare_worker.js`` with that
host as ORIGIN; add the route ``HOST/*``. Needs ``CLOUDFLARE_API_TOKEN`` (Zone:DNS:Edit,
Zone:Read, Workers Scripts:Edit, Workers Routes:Edit). Never prints the token.
Use ``--origin HOST`` to skip the Modal deploy.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import urllib.error
import urllib.request
import uuid
from pathlib import Path
from typing import cast

HERE = Path(__file__).resolve().parent
API = "https://api.cloudflare.com/client/v4"
WORKER_NAME = "modal-proxy-front"
PLACEHOLDER = "YOUR-WORKSPACE--YOUR-APP-proxy.us-east.modal.run"


def _send(req: urllib.request.Request) -> dict[str, object]:
    """Send a request to the fixed https Cloudflare API; return the JSON payload."""
    try:
        with urllib.request.urlopen(req, timeout=60) as resp:  # noqa: S310  # nosec B310
            return json.load(resp)
    except urllib.error.HTTPError as err:
        return json.load(err)


def cf(
    method: str,
    path: str,
    token: str,
    body: dict[str, object] | None = None,
) -> dict[str, object]:
    """Call the Cloudflare API and return the payload; exit on an API error."""
    data = None if body is None else json.dumps(body).encode()
    req = urllib.request.Request(  # noqa: S310 - fixed https URL
        API + path,
        data=data,
        method=method,
        headers={
            "Authorization": f"Bearer {token}",
            "Content-Type": "application/json",
        },
    )
    payload = _send(req)
    if not payload.get("success"):
        msgs = [e.get("message") for e in payload.get("errors", [])]
        sys.exit(f"Cloudflare {method} {path} failed: {msgs}")
    return payload


def rows(payload: dict[str, object]) -> list[dict[str, str]]:
    """Return the ``result`` list of a Cloudflare payload (string fields only)."""
    return cast("list[dict[str, str]]", payload["result"])


def upload_worker(account: str, token: str, origin: str) -> None:
    """Upload the Worker module (multipart) with ORIGIN filled in."""
    source = (HERE / "cloudflare_worker.js").read_text()
    if PLACEHOLDER not in source:
        sys.exit("cloudflare_worker.js no longer contains the ORIGIN placeholder")
    source = source.replace(PLACEHOLDER, origin)
    boundary = uuid.uuid4().hex
    meta = json.dumps({"main_module": "worker.js", "compatibility_date": "2026-01-01"})
    parts = [
        ("metadata", None, "application/json", meta),
        ("worker.js", "worker.js", "application/javascript+module", source),
    ]
    body = b""
    for name, filename, ctype, content in parts:
        disp = f'form-data; name="{name}"' + (
            f'; filename="{filename}"' if filename else ""
        )
        body += (
            f"--{boundary}\r\nContent-Disposition: {disp}\r\n"
            f"Content-Type: {ctype}\r\n\r\n{content}\r\n"
        ).encode()
    body += f"--{boundary}--\r\n".encode()
    req = urllib.request.Request(  # noqa: S310
        f"{API}/accounts/{account}/workers/scripts/{WORKER_NAME}",
        data=body,
        method="PUT",
        headers={
            "Authorization": f"Bearer {token}",
            "Content-Type": f"multipart/form-data; boundary={boundary}",
        },
    )
    payload = _send(req)
    if not payload.get("success"):
        errors = cast("list[dict[str, str]]", payload.get("errors", []))
        sys.exit(f"Worker upload failed: {[e.get('message') for e in errors]}")


def modal_deploy() -> str:
    """Deploy the proxy and return its ``*.modal.run`` host."""
    proc = subprocess.run(  # noqa: S603
        [
            shutil.which("modal") or "modal",
            "deploy",
            str(HERE / "modal_app_proxy.py"),
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    _ = sys.stdout.write(proc.stdout[-1500:])
    if proc.returncode:
        sys.exit(f"modal deploy failed:\n{proc.stderr[-1500:]}")
    # The output wraps long URLs across lines; join the lines before matching.
    text = re.sub(r"[\s│├└─]+", "", proc.stdout)
    match = re.search(r"https://([\w-]+(?:\.[\w-]+)*\.modal\.run)", text)
    if not match:
        sys.exit("Could not find the proxy's *.modal.run URL in the deploy output")
    return match.group(1)


def main() -> None:
    """Deploy, then create or update the DNS record, Worker and route."""
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    _ = parser.add_argument("host", help="public hostname, e.g. app.example.com")
    _ = parser.add_argument(
        "--origin",
        help="proxy *.modal.run host (skips the Modal deploy)",
    )
    args = parser.parse_args()
    token = os.environ.get("CLOUDFLARE_API_TOKEN")
    if not token:
        sys.exit("Set CLOUDFLARE_API_TOKEN (see the docstring for its permissions)")

    origin = args.origin or modal_deploy()
    print(f"origin: {origin}")

    zones = rows(cf("GET", "/zones?per_page=50", token))
    matches = [
        z
        for z in zones
        if args.host == z["name"] or args.host.endswith("." + z["name"])
    ]
    if not matches:
        sys.exit(f"No zone visible to this token contains {args.host}")
    zone = max(matches, key=lambda z: len(z["name"]))
    zone_id = zone["id"]
    print(f"zone: {zone['name']}")

    record = {"type": "CNAME", "name": args.host, "content": origin, "proxied": True}
    found = rows(cf("GET", f"/zones/{zone_id}/dns_records?name={args.host}", token))
    if found:
        path = f"/zones/{zone_id}/dns_records/{found[0]['id']}"
        _ = cf("PUT", path, token, record)
    else:
        _ = cf("POST", f"/zones/{zone_id}/dns_records", token, record)
    print("dns: ok")

    detail = cast(
        "dict[str, dict[str, str]]",
        cf("GET", f"/zones/{zone_id}", token)["result"],
    )
    upload_worker(detail["account"]["id"], token, origin)
    print("worker: ok")

    pattern = f"{args.host}/*"
    routes = rows(cf("GET", f"/zones/{zone_id}/workers/routes", token))
    if not any(r["pattern"] == pattern for r in routes):
        route: dict[str, object] = {"pattern": pattern, "script": WORKER_NAME}
        _ = cf("POST", f"/zones/{zone_id}/workers/routes", token, route)
    print(f"route: ok\nlive: https://{args.host}/ (first request may take ~20 s)")


if __name__ == "__main__":
    main()
