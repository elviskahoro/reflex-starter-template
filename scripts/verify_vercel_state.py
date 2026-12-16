# /// script
# requires-python = ">=3.11"
# dependencies = ["playwright"]
# ///
"""Browser check that Reflex state survives moving to a different Vercel instance.

Loads deployment A, clicks "Run demo", copies the browser's session storage (which holds
the Reflex client token) to deployment B (a different deployment, so a cold instance
with empty memory but the same Blob store), loads B and expects "Request #1 processed"
to be restored (from Blob or Runtime Cache) with no response of status 400 or above. Preview deployments
sit behind Deployment Protection, so pass a bypass secret (``--bypass`` or
``VERCEL_BYPASS``). Needs Google Chrome (``--chrome``).

Usage::

    uv run scripts/verify_vercel_state.py URL_A URL_B [--bypass SECRET] [--chrome PATH]
"""

import argparse
import json
import os
import re
import sys
from urllib.parse import urlencode

from playwright.sync_api import Response, sync_playwright

HTTP_ERROR_STATUS = 400
MARKER = re.compile(r"Request #1 processed")


def _open(url: str, bypass: str | None) -> str:
    """URL that also sets the protection-bypass cookie for the session."""
    if not bypass:
        return url
    query = urlencode(
        {"x-vercel-protection-bypass": bypass, "x-vercel-set-bypass-cookie": "true"},
    )
    return f"{url}?{query}"


def main() -> int:
    """Run the check and return a process exit code."""
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("url_a")
    ap.add_argument("url_b")
    ap.add_argument("--bypass", default=os.environ.get("VERCEL_BYPASS"))
    ap.add_argument("--chrome", default="/usr/bin/google-chrome")
    ap.add_argument(
        "--control",
        action="store_true",
        help="do not copy the token to B: state must NOT be restored",
    )
    args = ap.parse_args()

    failed: list[tuple[int, str]] = []

    def record(r: Response) -> None:
        if r.status >= HTTP_ERROR_STATUS:
            failed.append((r.status, r.url))

    with sync_playwright() as p:
        browser = p.chromium.launch(executable_path=args.chrome, args=["--no-sandbox"])
        ctx = browser.new_context()
        page_a = ctx.new_page()
        page_a.on("response", record)
        page_a.goto(_open(args.url_a, args.bypass), timeout=120_000)
        page_a.get_by_role("button", name="Run demo").click(timeout=120_000)
        page_a.get_by_text(MARKER).wait_for(state="attached", timeout=60_000)
        storage = page_a.evaluate("() => Object.assign({}, window.sessionStorage)")
        print("A: ran the demo; session keys:", sorted(storage))  # noqa: T201

        page_b = ctx.new_page()
        page_b.on("response", record)
        if not args.control:
            script = (
                f"const s = {json.dumps(storage)};"
                " for (const k in s) sessionStorage.setItem(k, s[k]);"
            )
            page_b.add_init_script(script)
        page_b.goto(_open(args.url_b, args.bypass), timeout=120_000)
        try:
            page_b.get_by_text(MARKER).wait_for(
                state="attached",
                timeout=15_000 if args.control else 60_000,
            )
            restored = True
        except Exception:  # noqa: BLE001
            restored = False
        browser.close()

    verdict = "restored" if restored else "NOT restored"
    print(f"B (other deployment): state {verdict}")  # noqa: T201
    print("responses >= 400:", failed)  # noqa: T201
    if args.control:  # a visitor without A's token must start empty
        return 1 if restored else 0
    return 0 if restored and not failed else 1


if __name__ == "__main__":
    sys.exit(main())
