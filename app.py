# ruff: noqa: SLF001  # no public Reflex hook to swap the state manager or add routes
"""Vercel Function entrypoint: the Reflex backend as an ASGI app.

The frontend is exported into frontend_dist/ by scripts/vercel_build.py at deploy time
and served by
this same Function, so it skips frontend compilation. A Function's filesystem is
read-only except /tmp,
so Reflex's working directories point there.
"""

import os
import sys
from pathlib import Path as _Path

# frontend_files is shared with the Modal deploy (vercel_dict is a PyPI package).
for _d in ("deploy/vercel", "deploy/modal"):
    sys.path.insert(0, str(_Path(__file__).parent / _d))

# Must be set before reflex is imported.
os.environ.setdefault("REFLEX_ENV_MODE", "prod")
os.environ.setdefault("REFLEX_WEB_WORKDIR", "/tmp/reflex-web")  # noqa: S108  # nosec B108
os.environ.setdefault("REFLEX_STATES_WORKDIR", "/tmp/reflex-states")  # noqa: S108  # nosec B108
# State that outlives one Function instance: Redis (Vercel Marketplace) when REDIS_URL
# is set,
# else Vercel Blob (see vercel_dict.reflex_state) when a Blob store is connected, else
# instance
# memory.
if os.environ.get("REDIS_URL"):
    os.environ.setdefault("REFLEX_STATE_MANAGER_MODE", "redis")
else:
    os.environ.setdefault("REFLEX_STATE_MANAGER_MODE", "memory")

from reflex_base.environment import environment  # noqa: E402

environment.REFLEX_SKIP_COMPILE.set(True)
if os.environ.get(
    "REFLEX_LOCAL_SINGLE_PORT",
):  # local testing only: serve the export too
    environment.REFLEX_MOUNT_FRONTEND_COMPILED_APP.set(True)

from pathlib import Path  # noqa: E402

from frontend_files import FrontendFiles  # noqa: E402
from reflex_base.config import get_config  # noqa: E402
from starlette.routing import Mount  # noqa: E402
from vercel_dict.reflex_state import (  # noqa: E402
    PrimeRuntimeCache,
    StateManagerVercelBlob,
    blob_store_from_env,
    runtime_cache_mode,
    state_cache_from_env,
)

from web.web import app as reflex_app  # noqa: E402

# The manager is `vercel_dict.reflex_state` (PyPI `vercel-dict`); it shares Blob/cache
# classes with `vercel_dict.Dict` but stores its own `reflex-state/...` pickles. See
# deploy/vercel/README.md.
if not os.environ.get("REDIS_URL") and (_store := blob_store_from_env()) is not None:
    # A Function can be frozen between events, so write through by default; raise
    # BLOB_STATE_DEBOUNCE_SECONDS to batch writes and cut Blob operations.
    reflex_app._state_manager = StateManagerVercelBlob(  # pyright: ignore[reportPrivateUsage]
        store=_store,
        # Runtime Cache in front of Blob. On by default on Vercel;
        # REFLEX_RUNTIME_CACHE=off disables it (see vercel_dict.reflex_state).
        cache=state_cache_from_env(),
        cache_ttl=int(os.environ.get("RUNTIME_CACHE_TTL_SECONDS", "300")),
        debug=bool(os.environ.get("BLOB_STATE_DEBUG")),
        _write_debounce_seconds=float(
            os.environ.get("BLOB_STATE_DEBOUNCE_SECONDS", "0"),
        ),
    )

from web.components.auth import routes as auth_routes  # noqa: E402

if reflex_app._api is not None:  # pyright: ignore[reportPrivateUsage]
    reflex_app._api.routes.extend(auth_routes())  # pyright: ignore[reportPrivateUsage]

# Serve the exported frontend from the same Function, after Reflex's own routes
# (/ping, /_event, /_upload), the way Reflex's single-port mode does.
_dist = Path(__file__).parent / "frontend_dist"
if _dist.is_dir() and reflex_app._api is not None:  # pyright: ignore[reportPrivateUsage]
    reflex_app._api.routes.append(  # pyright: ignore[reportPrivateUsage]
        Mount(
            "/",
            app=FrontendFiles(
                directory=_dist,
                html=True,
                encodings=get_config().frontend_compression_formats,
            ),
            name="frontend",
        ),
    )

app = reflex_app()
if runtime_cache_mode() == "vercel":
    # Let background event tasks reach the Runtime Cache the platform attaches to each
    # request.
    app = PrimeRuntimeCache(app)
