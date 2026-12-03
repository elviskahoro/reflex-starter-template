"""Vercel build step: export the Reflex frontend into frontend_dist/ for the Function to serve.

The exported JS holds the backend URL, so it is built with this deployment's own origin:
production builds use the stable project domain, previews use their unique URL.
"""

import os
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def main() -> None:
    """Export the frontend into frontend_dist/ with this deployment's backend URL."""
    host = (
        os.environ.get("VERCEL_PROJECT_PRODUCTION_URL")
        if os.environ.get("VERCEL_ENV") == "production"
        else os.environ.get("VERCEL_URL")
    )
    env = {**os.environ, "REFLEX_ENV_MODE": "prod"}
    # An explicit REFLEX_API_URL (project env var) wins, e.g. a custom domain.
    if host and not os.environ.get("REFLEX_API_URL"):
        env["REFLEX_API_URL"] = f"https://{host}"
    subprocess.run(
        [sys.executable, "-m", "reflex", "export", "--frontend-only", "--no-zip"],
        cwd=ROOT,
        env=env,
        check=True,
    )
    dist = ROOT / "frontend_dist"
    shutil.rmtree(dist, ignore_errors=True)
    shutil.copytree(ROOT / ".web" / "build" / "client", dist)
    print(
        f"Frontend exported to {dist} (api url: {env.get('REFLEX_API_URL', 'default')})",
    )


if __name__ == "__main__":
    main()
