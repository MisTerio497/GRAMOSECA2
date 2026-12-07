import logging
from typing import Any

import httpx
from fastapi import HTTPException


async def test_connect(bot_token: str) -> dict:
    if not bot_token:
        raise HTTPException(400, "bot_token не задан")
    url = f"https://api.telegram.org/bot{bot_token}/getMe"
    try:
        async with httpx.AsyncClient(timeout=10.0) as client:
            r = await client.get(url)
            r.raise_for_status()
            return r.json()
    except httpx.HTTPStatusError:
        raise HTTPException(502, "Неверный токен или Telegram недоступен")
    except httpx.RequestError:
        raise HTTPException(502, "Не удалось подключиться к Telegram")


async def send_telegram_message(
    text: str,
    chat_id: str,
    bot_token: str,
):
    if not bot_token or not chat_id:
        raise HTTPException(400, "Telegram не настроен")

    url = f"https://api.telegram.org/bot{bot_token}/sendMessage"

    try:
        async with httpx.AsyncClient(timeout=10.0) as client:
            response = await client.post(
                url,
                json={
                    "chat_id": chat_id,
                    "text": text,
                    "parse_mode": "HTML",
                },
            )

            response.raise_for_status()
            return response.json()

    except httpx.HTTPStatusError as e:
        raise HTTPException(
            status_code=502,
            detail=f"Ошибка Telegram API: {e.response.text}",
        )

    except httpx.RequestError:
        raise HTTPException(
            status_code=502,
            detail="Не удалось подключиться к Telegram",
        )


"""Получение chat_id групп через getUpdates и getChat."""

logger = logging.getLogger(__name__)

TELEGRAM_API = "https://api.telegram.org/bot{token}/{method}"


async def fetch_chat_ids(bot_token: str) -> dict[str, Any]:
    """Возвращает список чатов (групп/каналов), которые видны в getUpdates.

    Шаги:
      1. deleteWebhook — иначе getUpdates вернёт пусто.
      2. getUpdates — собираем уникальные chat_id из всех update.
      3. getChat — для каждого chat_id тянем title/type (чтобы показать человеку).

    Возвращает:
        {
          "ok": True,
          "webhook_removed": True,
          "chats": [
              {"id": -1002203946565, "title": "Моя группа", "type": "supergroup"},
              ...
          ],
          "raw_updates_count": 12,
        }
    """
    if not bot_token:
        return {"ok": False, "error": "bot_token пуст", "chats": []}

    async with httpx.AsyncClient(timeout=15) as client:
        # 1. Снимаем webhook
        try:
            r = await client.get(
                TELEGRAM_API.format(token=bot_token, method="deleteWebhook")
            )
            webhook_removed = r.json().get("ok", False)
        except httpx.HTTPError as e:
            logger.exception("deleteWebhook failed")
            return {"ok": False, "error": f"deleteWebhook: {e}", "chats": []}

        # 2. getUpdates
        try:
            r = await client.get(
                TELEGRAM_API.format(token=bot_token, method="getUpdates"),
                params={
                    "allowed_updates": '["message","my_chat_member","channel_post"]'
                },
            )
            data = r.json()
        except httpx.HTTPError as e:
            logger.exception("getUpdates failed")
            return {"ok": False, "error": f"getUpdates: {e}", "chats": []}

        if not data.get("ok"):
            return {
                "ok": False,
                "error": data.get("description", "getUpdates вернул ok=false"),
                "chats": [],
            }

        updates = data.get("result", [])

        # 3. Собираем уникальные chat_id
        chat_ids: set[int] = set()
        for upd in updates:
            for key in (
                "message",
                "edited_message",
                "channel_post",
                "edited_channel_post",
                "my_chat_member",
            ):
                obj = upd.get(key)
                if not obj:
                    continue
                chat = obj.get("chat") or {}
                cid = chat.get("id")
                if cid is not None:
                    chat_ids.add(cid)

        # 4. getChat по каждому id
        chats: list[dict[str, Any]] = []
        for cid in chat_ids:
            try:
                r = await client.get(
                    TELEGRAM_API.format(token=bot_token, method="getChat"),
                    params={"chat_id": cid},
                )
                info = r.json()
                if info.get("ok"):
                    c = info["result"]
                    chats.append(
                        {
                            "id": c.get("id"),
                            "title": c.get("title")
                            or c.get("username")
                            or str(c.get("id")),
                            "type": c.get("type"),
                        }
                    )
                else:
                    chats.append({"id": cid, "title": str(cid), "type": "unknown"})
            except httpx.HTTPError:
                chats.append({"id": cid, "title": str(cid), "type": "unknown"})

        # сортируем: сначала супергруппы/группы, потом каналы
        order = {"supergroup": 0, "group": 1, "channel": 2}
        chats.sort(key=lambda x: (order.get(x["type"], 9), x["id"]))

        return {
            "ok": True,
            "webhook_removed": webhook_removed,
            "chats": chats,
            "raw_updates_count": len(updates),
        }
