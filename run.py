"""run.py: единая точка входа — API + статика dist/ в одном процессе."""

import logging
from pathlib import Path

from fastapi import FastAPI
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from api.api import app as backend_app

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

FRONTEND_DIR = Path(__file__).resolve().parent / "dist"
INDEX_FILE = FRONTEND_DIR / "index.html"

# Корневое приложение.
app = FastAPI(title="My App", lifespan=backend_app.router.lifespan_context)

# 1. API под /api
app.mount("/api", backend_app)

# 2. Статика фронтенда
app.mount("/assets", StaticFiles(directory=FRONTEND_DIR / "assets"), name="assets")


# 3. SPA-fallback — строго последним
@app.get("/{full_path:path}")
async def spa(full_path: str):
    candidate = FRONTEND_DIR / full_path
    if candidate.is_file():
        return FileResponse(candidate)
    return FileResponse(INDEX_FILE)


logger.info("Собрано: /api → api.main, / → dist/")
