import uuid

from fastapi import APIRouter, HTTPException

from ..config import DB_PATH
from ..schemas import KeywordClient, KeywordServer
from ..storage import load_db, save_db

router = APIRouter(prefix="/keywords", tags=["keywords"])


def ensure_category_exists(db: dict, category_id: str) -> None:
    if not category_id:
        raise HTTPException(400, "category_id обязателен")
    categories = db.get("categories", [])
    if not any(c.get("id") == category_id for c in categories):
        raise HTTPException(400, "Такой категории не существует")


@router.get("")
async def get_keywords():
    db = load_db(DB_PATH)
    return db.get("keywords", [])


@router.post("", status_code=201)
async def add_keyword(keyword: KeywordClient):
    db = load_db(DB_PATH)
    keywords = db.setdefault("keywords", [])

    category_id: str = str(getattr(keyword, "category_id", None))
    ensure_category_exists(db, category_id)

    for item in keywords:
        if item["name"].lower() == keyword.name.lower():
            raise HTTPException(400, "Такое ключевое слово уже существует")

    new_keyword = KeywordServer(id=str(uuid.uuid4()), **keyword.model_dump())
    keywords.append(new_keyword.model_dump())
    save_db(DB_PATH, db)
    return {"message": "Ключевое слово добавлено", "keyword": new_keyword}


@router.delete("/{keyword_id}")
def delete_keyword(keyword_id: str):
    db = load_db(DB_PATH)
    keywords = db.get("keywords", [])

    keyword = next((k for k in keywords if k["id"] == keyword_id), None)
    if keyword is None:
        raise HTTPException(404, "Ключевое слово не найдено")

    keywords.remove(keyword)
    save_db(DB_PATH, db)
    return {"message": "Ключевое слово удалено", "keyword": keyword}
