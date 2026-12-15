# /// script
# requires-python = ">=3.11"
# dependencies = ["playwright", "modal>=1.6.3"]
# ///
"""Browser check that a deployed Modal variant restores visitor state.

Runs "Run demo" on the index page, then either replaces the app's containers or
waits out the 120 s proxy session, reloads, and expects "Request #1" to be back
with no response of status 400 or above. Needs Modal credentials in the
environment and Google Chrome (``--chrome``, default ``/usr/bin/google-chrome``).

Usage::

    uv run scripts/verify_modal_state.py URL APP_NAME [--expire] [--chrome PATH]

URL is the proxy address (variant 4) or the front door (variant 3), never the
``*.modal.direct`` Server address. APP_NAME is e.g. ``reflex-starter-proxy``.
"""

import argparse
import json
import re
import subprocess
import sys
import time

from playwright.sync_api import Response, sync_playwright

SESSION_EXPIRY_S = 130
HTTP_ERROR_STATUS = 400
MARKER = re.compile(r"Request #1 processed")


def _modal(*args: str) -> str:
    return subprocess.run(  # noqa: S603
        [sys.executable, "-m", "modal", *args],
        capture_output=True,
        text=True,
        check=True,
    ).stdout


def _stop_containers(app_name: str) -> None:
    """Stop only this app's containers; the workspace may hold other apps."""
    for c in json.loads(_modal("container", "list", "--json") or "[]"):
        if c.get("app_name") == app_name:
            _modal("container", "stop", c["container_id"])


def main() -> int:
    """Run the check and return a process exit code."""
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("url")
    ap.add_argument("app_name")
    ap.add_argument("--expire", action="store_true", help="wait out the session")
    ap.add_argument("--chrome", default="/usr/bin/google-chrome")
    args = ap.parse_args()

    failed: list[tuple[int, str]] = []
    with sync_playwright() as p:
        browser = p.chromium.launch(
            executable_path=args.chrome,
            args=["--no-sandbox"],
        )
        page = browser.new_page()

        def record(r: Response) -> None:
            if r.status >= HTTP_ERROR_STATUS:
                failed.append((r.status, r.url))

        page.on("response", record)
        page.goto(args.url, timeout=120_000)
        page.get_by_role("button", name="Run demo").click(timeout=120_000)
        # The text can sit in a collapsed block, so wait for it to exist, not show.
        page.get_by_text(MARKER).wait_for(state="attached", timeout=60_000)
        if args.expire:
            time.sleep(SESSION_EXPIRY_S)
        else:
            _stop_containers(args.app_name)
            time.sleep(10)
        page.reload(timeout=120_000)
        try:
            page.get_by_text(MARKER).wait_for(state="attached", timeout=60_000)
            restored = True
        except Exception:  # noqa: BLE001
            restored = False
        browser.close()

    print("state restored" if restored else "state NOT restored")  # noqa: T201
    print("responses >= 400:", failed)  # noqa: T201
    return 0 if restored and not failed else 1


if __name__ == "__main__":
    sys.exit(main())
