"""scheduler.py: проверка расписания публикаций по дням недели.

Хранит конфиг в db["scheduler"]:
    {"enabled": false, "schedule": [{"id": ..., "day": ..., "time": ...}]}

Дни: "пн"…"вс", полные названия, "будни", "выходные", "каждый день", "*".
Время: "HH:MM" (24 часа). Часовой пояс — Europe/Moscow.
"""

import logging
import re
import uuid
from datetime import datetime
from zoneinfo import ZoneInfo

from ..config import DB_PATH
from ..schemas import ScheduleItemInServer
from ..storage import load_db, save_db

logger = logging.getLogger(__name__)

TIMEZONE = ZoneInfo("Europe/Moscow")

# индексы weekday(): 0 = понедельник … 6 = воскресенье
RU_SHORT = {0: "пн", 1: "вт", 2: "ср", 3: "чт", 4: "пт", 5: "сб", 6: "вс"}
RU_FULL = {
    0: "понедельник",
    1: "вторник",
    2: "среда",
    3: "четверг",
    4: "пятница",
    5: "суббота",
    6: "воскресенье",
}
ALL_DAYS = ("каждый день", "ежедневно", "*")

# '9:30' и '09:30' — оба допустимы на входе
TIME_RE = re.compile(r"^([01]?\d|2[0-3]):([0-5]\d)$")


# Конфиг


def get_scheduler_config() -> dict:
    """Возвращает конфиг планировщика (с дефолтом, если его нет)."""
    db = load_db(DB_PATH)
    cfg = db.get("scheduler") or {}
    return {
        "enabled": bool(cfg.get("enabled", False)),
        "schedule": list(cfg.get("schedule", [])),
    }


def set_scheduler_enabled(enabled: bool) -> dict:
    """Включает/выключает планировщик целиком и сохраняет в БД."""
    db = load_db(DB_PATH)
    cfg = db.setdefault("scheduler", {"enabled": False, "schedule": []})
    cfg["enabled"] = bool(enabled)
    save_db(DB_PATH, db)
    logger.info("scheduler: %s", "включён" if enabled else "выключен")
    return get_scheduler_config()


# Нормализация / валидация


def _norm_day(day: str) -> str:
    return (day or "").lower().strip()


def _norm_time(time: str) -> str | None:
    """'9:30' / '09:30' → '09:30'. None, если формат неверный."""
    time = (time or "").strip()
    try:
        return datetime.strptime(time, "%H:%M").strftime("%H:%M")
    except ValueError:
        return None


def _validate_day(day: str) -> str:
    """Проверяет день, возвращает нормализованную строку. Бросает ValueError."""
    day = _norm_day(day)
    if not day:
        raise ValueError("day: пусто")

    valid_single = set(RU_SHORT.values()) | {v.lower() for v in RU_FULL.values()}
    if day in ALL_DAYS or day in ("будни", "выходные") or day in valid_single:
        return day

    # перечисление: 'вт,чт' — каждый кусок должен быть валидным
    parts = [p.strip() for p in day.split(",") if p.strip()]
    if parts and all(p in valid_single for p in parts):
        return ",".join(parts)

    raise ValueError(f"day: неизвестный день '{day}'")


def _validate_time(time: str) -> str:
    """Приводит '9:30' → '09:30'. Бросает ValueError."""
    time = (time or "").strip()
    if not TIME_RE.match(time):
        raise ValueError(f"time: нужен формат HH:MM, получено {time!r}")
    h, m = time.split(":")
    return f"{int(h):02d}:{m}"


def _day_matches(day: str, weekday: int) -> bool:
    """Совпадает ли день из расписания с текущим weekday (0=пн).

    Поддерживает: 'пн', 'понедельник', 'будни', 'выходные',
    'каждый день', '*', перечисление 'вт,чт'.
    """
    day = _norm_day(day)
    if not day:
        return False
    if day in ALL_DAYS:
        return True
    if day == "будни":
        return weekday < 5
    if day == "выходные":
        return weekday >= 5

    # перечисление через запятую
    parts = [p.strip() for p in day.split(",") if p.strip()]
    current = {RU_SHORT[weekday], RU_FULL[weekday]}
    return any(p in current for p in parts)


# Проверка «пора ли публиковать»


def is_time_to_post(now: datetime | None = None) -> dict:
    """Проверяет, пора ли публиковать пост прямо сейчас.

    Возвращает:
        {
          "should_post": bool,
          "reason": str,
          "matched": dict | None,
          "current_day": str,
          "current_time": str,
        }
    """
    config = get_scheduler_config()

    if not config["enabled"]:
        return {
            "should_post": False,
            "reason": "Планировщик выключен",
            "matched": None,
        }

    now = now or datetime.now(TIMEZONE)
    if now.tzinfo is None:
        now = now.replace(tzinfo=TIMEZONE)

    weekday = now.weekday()
    current_day = RU_FULL[weekday]
    current_time = now.strftime("%H:%M")

    for item in config["schedule"]:
        if not isinstance(item, dict):
            continue
        time_norm = _norm_time(item.get("time", ""))
        category_id = item.get("category_id", "")
        if time_norm is None:
            logger.warning("scheduler: некорректное время %r", item.get("time"))
            continue
        if _day_matches(item.get("day", ""), weekday) and time_norm == current_time:
            return {
                "should_post": True,
                "reason": "Совпадение по расписанию",
                "matched": item,
                "current_day": current_day,
                "current_time": current_time,
                "category_id": category_id,
            }

    return {
        "should_post": False,
        "reason": "Нет совпадений в расписании",
        "matched": None,
        "current_day": current_day,
        "current_time": current_time,
    }


# Добавление / удаление записей
def add_schedule_item(day: str, time: str, category_id: str) -> ScheduleItemInServer:
    day_norm = _validate_day(day)
    time_norm = _validate_time(time)

    if not category_id or not category_id.strip():
        raise ValueError("category_id: пусто")

    db = load_db(DB_PATH)

    categories = db.get("categories", [])
    if not any(c.get("id") == category_id for c in categories):
        raise ValueError(f"category_id '{category_id}': категория не найдена")

    cfg = db.setdefault("scheduler", {"enabled": False, "schedule": []})
    schedule = cfg.setdefault("schedule", [])

    item = ScheduleItemInServer(
        day=day_norm,
        time=time_norm,
        category_id=category_id,
        id=str(uuid.uuid4()),
    )

    schedule.append(item.model_dump())

    save_db(DB_PATH, db)
    logger.info("scheduler: добавлена запись %s", item.id)
    return item


def remove_schedule_item(item_id: str) -> bool:
    """Удаляет запись по id. Возвращает True, если удалили."""
    db = load_db(DB_PATH)
    cfg = db.get("scheduler") or {}
    schedule = cfg.get("schedule", [])
    new_schedule = [i for i in schedule if i.get("id") != item_id]
    if len(new_schedule) == len(schedule):
        return False
    cfg["schedule"] = new_schedule
    db["scheduler"] = cfg
    save_db(DB_PATH, db)
    logger.info("scheduler: удалена запись '%s'", item_id)
    return True
