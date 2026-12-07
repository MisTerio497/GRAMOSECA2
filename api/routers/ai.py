"""routers/ai.py: настройки AI и ручная генерация поста."""

import logging

from fastapi import APIRouter, HTTPException

from ..config import DB_PATH
from ..schemas import AISettingsUpdate
from ..services.post import _generate_post
from ..storage import load_db, save_db

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/ai", tags=["ai"])


@router.get("/settings")
async def get_ai_settings():
    db = load_db(DB_PATH)
    ai = db.get("ai", {})
    return {
        "url": ai.get("url", ""),
        "model_name": ai.get("model_name", ""),
        "api_key": ai.get("api_key", ""),
        "configured": bool(ai.get("url") and ai.get("api_key")),
    }


@router.put("/settings")
async def set_ai_settings(data: AISettingsUpdate):
    db = load_db(DB_PATH)
    ai = db.setdefault("ai", {"url": "", "model_name": "", "api_key": ""})

    for key, value in data.model_dump(exclude_unset=True).items():
        if value is not None:
            ai[key] = value

    save_db(DB_PATH, db)
    return {"message": "Настройки AI обновлены"}


@router.post("/generate")
async def generate_post(category_id: str):
    try:
        db_data = load_db(DB_PATH)
        ai = db_data.get("ai", {})
        result = await _generate_post(ai, db_data, category_id)
        if result is not str:
            return {"status": "failed", "message": "путь к посту не может быть None"}
        return {
            "status": "success",
            "post_path": f"{result}",
            "message": "Пост создан и отправлен",
        }
    except ValueError as e:
        raise HTTPException(400, str(e))
    except Exception:
        logger.exception("generate_post failed")
        raise HTTPException(500, "Не удалось создать или отправить пост")
