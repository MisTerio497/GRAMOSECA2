from fastapi import APIRouter, HTTPException

from ..config import DB_PATH
from ..schemas import TelegramBotSettingsUpdate
from ..services.telegram import fetch_chat_ids, test_connect
from ..storage import load_db, save_db

router = APIRouter(prefix="/telegram", tags=["telegram"])


@router.get("/settings")
async def get_telegram_settings():
    db = load_db(DB_PATH)
    return {
        "telegram_bot_api": db.get("telegram_bot_api", ""),
        "telegram_chat_id": db.get("telegram_chat_id", ""),
        "configured": bool(db.get("telegram_bot_api") and db.get("telegram_chat_id")),
    }


@router.put("/settings")
async def set_telegram_settings(data: TelegramBotSettingsUpdate):
    db = load_db(DB_PATH)
    for key, value in data.model_dump(exclude_unset=True).items():
        if value is not None:
            db[key] = value
    save_db(DB_PATH, db)
    return {"message": "Настройки Telegram обновлены"}


@router.get("/chats")
async def list_bot_chats():
    """Показать чаты, которые бот «видит» в getUpdates.

    ВНИМАНИЕ: снимает webhook. После — при необходимости переустановите.
    """
    db = load_db(DB_PATH)
    token = db.get("telegram_bot_api")
    try:
        await test_connect(token)
    except Exception as e:
        raise RuntimeError(f"Не удалось подключиться к Telegram: {e}") from e
    if not token:
        raise HTTPException(400, "telegram_bot_api не задан в настройках")

    result = await fetch_chat_ids(token)
    if not result.get("ok"):
        raise HTTPException(502, result.get("error", "не удалось получить чаты"))
    return result


# @router.post("/send")
# async def telegram_send(data: TelegramMessage):
#     db = load_db(DB_PATH)
#     bot_token = db.get("telegram_bot_api")
#
#     if not bot_token:
#         raise HTTPException(500, "Telegram не настроен")
#
#     result = await send_telegram_message(data.text, chat_id, bot_token)
#     return {"message": "Сообщение отправлено", "telegram": result}
