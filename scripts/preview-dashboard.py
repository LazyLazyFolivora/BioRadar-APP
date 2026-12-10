"""Local dashboard preview using the real backend data endpoint (no SQL/MCP)."""
import argparse
import sys
from contextlib import asynccontextmanager
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles
import uvicorn
from radar_backend.config import Settings
from radar_backend.dashboard import DashboardStore, dashboard_router


def create_preview():
    settings = Settings(_env_file=None, auth_secret="local-dashboard-preview-only-1234567890")
    store = DashboardStore(settings)

    @asynccontextmanager
    async def lifespan(app):
        store.warm()
        yield
        store.close()

    app = FastAPI(lifespan=lifespan)
    app.include_router(dashboard_router(settings, store))
    app.mount("/", StaticFiles(directory=ROOT / "app/src/main/assets", html=True))
    return app


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=18766)
    args = parser.parse_args()
    uvicorn.run(create_preview(), host="127.0.0.1", port=args.port)
