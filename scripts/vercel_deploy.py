"""Idempotent Vercel deploy for agents: link, durable state, domain, deploy, smoke test.

Usage (token from the environment, never printed)::

    VERCEL_TOKEN=... uv run python scripts/vercel_deploy.py \
        --project reflex-starter-template --scope <team-slug> [--domain example.com]

Each step is safe to repeat. See deploy/vercel/README.md for the full guide.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import subprocess
import sys
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
API = "https://api.vercel.com"
STORE_NAME_SUFFIX = "-state"
HTTP_OK = 200


def _api(
    method: str,
    path: str,
    token: str,
    body: dict[str, object] | None = None,
) -> dict[str, object]:
    request = urllib.request.Request(  # noqa: S310
        f"{API}{path}",
        method=method,
        data=json.dumps(body).encode() if body is not None else None,
        headers={
            "Authorization": f"Bearer {token}",
            "Content-Type": "application/json",
        },
    )
    try:
        with urllib.request.urlopen(request, timeout=60) as response:  # noqa: S310
            return json.load(response)
    except urllib.error.HTTPError as error:
        detail = error.read().decode()[:300]
        msg = f"{method} {path} failed with {error.code}: {detail}"
        raise SystemExit(msg) from error


def _cli(scope: str, *args: str) -> str:
    # The CLI reads VERCEL_TOKEN from the environment, so the token never appears in argv.
    result = subprocess.run(  # noqa: S603
        ["npx", "-y", "vercel@latest", *args, "--scope", scope],  # noqa: S607
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=False,
    )
    if result.returncode:
        raise SystemExit(
            f"vercel {args[0]} failed:\n{result.stdout}{result.stderr}"[-1500:],
        )
    return result.stdout + result.stderr


def _link(token: str, scope: str, project: str) -> tuple[str, str]:
    team = _api("GET", "/v2/teams?limit=100", token)
    teams = {t["slug"]: t["id"] for t in team.get("teams", [])}
    if scope not in teams:
        msg = f"scope {scope!r} not found; the token sees {sorted(teams)}"
        raise SystemExit(msg)
    team_id = str(teams[scope])
    info = _api("GET", f"/v9/projects/{project}?teamId={team_id}", token)
    (ROOT / ".vercel").mkdir(exist_ok=True)
    (ROOT / ".vercel" / "project.json").write_text(
        json.dumps({"projectId": info["id"], "orgId": team_id}),
    )
    print(f"linked {project} ({team_id})")
    return team_id, project


def _ensure_blob(token: str, scope: str, team_id: str, project: str) -> None:
    envs = _api("GET", f"/v9/projects/{project}/env?teamId={team_id}", token)
    keys = {e["key"] for e in envs.get("envs", [])}
    if "BLOB_READ_WRITE_TOKEN" in keys:
        print("blob store already connected")
        return
    _cli(
        scope,
        "blob",
        "create-store",
        f"{project}{STORE_NAME_SUFFIX}",
        "--access",
        "private",
        "--region",
        "iad1",
        "--yes",
        "--environment",
        "production",
    )
    print("created and connected a private blob store")


def _attach_domain(token: str, team_id: str, project: str, domain: str) -> None:
    current = _api("GET", f"/v9/projects/{project}/domains?teamId={team_id}", token)
    if domain not in {d["name"] for d in current.get("domains", [])}:
        _api(
            "POST",
            f"/v10/projects/{project}/domains?teamId={team_id}",
            token,
            {"name": domain},
        )
    # The frontend bakes its backend URL in at build time, so pin it to the domain.
    _api(
        "POST",
        f"/v10/projects/{project}/env?teamId={team_id}&upsert=true",
        token,
        {
            "key": "REFLEX_API_URL",
            "value": f"https://{domain}",
            "type": "plain",
            "target": ["production"],
        },
    )
    print(f"domain {domain} attached; REFLEX_API_URL pinned")
    print("DNS: apex A 76.76.21.21, or subdomain CNAME cname.vercel-dns.com (DNS only)")


async def _websocket_ok(origin: str) -> bool:
    import websockets  # noqa: PLC0415

    url = origin.replace("https://", "wss://") + "/_event/?EIO=4&transport=websocket"
    async with websockets.connect(url, origin=origin) as socket:
        return (await asyncio.wait_for(socket.recv(), 15)).startswith("0{")


def _smoke(origin: str) -> None:
    with urllib.request.urlopen(f"{origin}/ping", timeout=30) as response:  # noqa: S310
        if response.status != HTTP_OK:
            msg = f"/ping returned {response.status}"
            raise SystemExit(msg)
    if not asyncio.run(_websocket_ok(origin)):
        msg = "WebSocket handshake did not return an engine.io open packet"
        raise SystemExit(msg)
    print(f"smoke ok: {origin} (/ping 200, websocket open)")


def main() -> None:
    """Run the deploy steps in order."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--project", required=True)
    parser.add_argument("--scope", required=True, help="Vercel team slug")
    parser.add_argument("--domain", help="custom domain to attach (production)")
    parser.add_argument("--skip-deploy", action="store_true")
    args = parser.parse_args()
    token = os.environ.get("VERCEL_TOKEN")
    if not token:
        sys.exit("set VERCEL_TOKEN (see deploy/vercel/README.md)")
    team_id, project = _link(token, args.scope, args.project)
    _ensure_blob(token, args.scope, team_id, project)
    if args.domain:
        _attach_domain(token, team_id, project, args.domain)
    if args.skip_deploy:
        return
    out = _cli(args.scope, "deploy", "--prod", "--yes")
    print(out[-400:])
    if args.domain:
        _smoke(f"https://{args.domain}")


if __name__ == "__main__":
    main()
