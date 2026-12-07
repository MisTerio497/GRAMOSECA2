import uuid

from fastapi import APIRouter, HTTPException

from ..config import DB_PATH
from ..schemas import CategoryClient, CategoryServer
from ..storage import load_db, save_db

router = APIRouter(prefix="/categories", tags=["categories"])


@router.get("")
async def get_category():
    db = load_db(DB_PATH)
    return db.get("categories", [])


@router.post("", status_code=201)
async def add_category(category: CategoryClient):
    db = load_db(DB_PATH)
    categories = db.setdefault("categories", [])

    for item in categories:
        if item["name"].lower() == category.name.lower():
            raise HTTPException(400, "Такая категория уже существует")

    new_category = CategoryServer(id=str(uuid.uuid4()), **category.model_dump())
    categories.append(new_category.model_dump())
    save_db(DB_PATH, db)
    return {"message": "Категория добавлена", "category": new_category}


@router.delete("/{category_id}")
def delete_category(category_id: str):
    db = load_db(DB_PATH)
    categories = db.get("categories", [])

    category = next((k for k in categories if k["id"] == category_id), None)
    if category is None:
        raise HTTPException(404, "Категория не найдена")

    # 1. Удаляем статьи этой категории
    articles = db.get("articles", [])
    removed_articles = [a for a in articles if a.get("category_id") == category_id]
    db["articles"] = [a for a in articles if a.get("category_id") != category_id]

    # 2. Удаляем ключевые слова этой категории
    keywords = db.get("keywords", [])
    removed_keywords = [
        k
        for k in keywords
        if k.get("category_id") == category_id or k.get("categories_id") == category_id
    ]
    db["keywords"] = [
        k
        for k in keywords
        if k.get("category_id") != category_id and k.get("categories_id") != category_id
    ]

    # 3. Удаляем записи расписания этой категории.
    #    scheduler — объект {"enabled": bool, "schedule": [...]}, а не список.
    scheduler = db.get("scheduler") or {}
    schedule = scheduler.get("schedule", [])
    removed_schedule = [s for s in schedule if s.get("category_id") == category_id]
    scheduler["schedule"] = [s for s in schedule if s.get("category_id") != category_id]
    # Если расписание стало пустым — выключаем планировщик, иначе он будет
    # крутиться вхолостую.
    if not scheduler["schedule"]:
        scheduler["enabled"] = False
    db["scheduler"] = scheduler

    # 4. Удаляем саму категорию
    categories.remove(category)

    save_db(DB_PATH, db)
    return {
        "message": "Категория и связанные данные удалены",
        "category": category,
        "removed_articles": len(removed_articles),
        "removed_keywords": len(removed_keywords),
        "removed_schedule": len(removed_schedule),
    }
