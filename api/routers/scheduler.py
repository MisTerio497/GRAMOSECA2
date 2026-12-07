from fastapi import APIRouter, HTTPException

from ..schemas import ScheduleItemInClient
from ..services.scheduler import (
    add_schedule_item,
    get_scheduler_config,
    is_time_to_post,
    remove_schedule_item,
    set_scheduler_enabled,
)

router = APIRouter(prefix="/scheduler", tags=["scheduler"])


@router.get("")
async def get_scheduler():
    return get_scheduler_config()


@router.post("/enable")
async def enable_scheduler():
    return set_scheduler_enabled(True)


@router.post("/disable")
async def disable_scheduler():
    return set_scheduler_enabled(False)


@router.get("/check")
async def check_scheduler():
    """Проверить, сработало бы правило прямо сейчас (без публикации)."""
    return is_time_to_post()


@router.post("/items", status_code=201)
async def add_item(data: ScheduleItemInClient):
    try:
        item = add_schedule_item(data.day, data.time, data.category_id)
    except ValueError as e:
        raise HTTPException(400, str(e))
    return {"message": "Запись добавлена", "item": item}


@router.delete("/items/{item_id}")
async def delete_item(item_id: str):
    """Удалить запись расписания по id."""
    if not remove_schedule_item(item_id):
        raise HTTPException(404, f"Запись '{item_id}' не найдена")
    return {"message": f"Запись '{item_id}' удалена"}
