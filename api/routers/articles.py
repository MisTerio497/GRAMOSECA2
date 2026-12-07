import uuid

from fastapi import APIRouter, HTTPException

from ..config import DB_PATH
from ..schemas import ArticleClient, ArticleServer
from ..storage import load_db, save_db

router = APIRouter(prefix="/articles", tags=["articles"])


def ensure_category_exists(db: dict, category_id: str) -> None:
    if not category_id:
        raise HTTPException(400, "category_id обязателен")
    categories = db.get("categories", [])
    if not any(c.get("id") == category_id for c in categories):
        raise HTTPException(400, "Такой категории не существует")


@router.get("")
async def get_articles():
    db = load_db(DB_PATH)
    return db.get("articles", [])


@router.post("", status_code=201)
async def add_article(article: ArticleClient):
    db = load_db(DB_PATH)
    articles = db.setdefault("articles", [])

    # 1. Проверка, что категория существует
    category_id = str(getattr(article, "category_id", None))
    ensure_category_exists(db, category_id)

    # 2. Проверка дубликата URL
    for item in articles:
        if item["url"] == article.url:
            raise HTTPException(400, "Такой источник уже существует")

    # 3. Создание
    new_article = ArticleServer(id=str(uuid.uuid4()), **article.model_dump())
    articles.append(new_article.model_dump())
    save_db(DB_PATH, db)
    return {"message": "Источник добавлен", "article": new_article}


@router.delete("/{article_id}")
async def delete_article(article_id: str):
    db = load_db(DB_PATH)
    articles = db.get("articles", [])

    article = next((i for i in articles if i["id"] == article_id), None)
    if article is None:
        raise HTTPException(404, "Источник не найден")

    articles.remove(article)
    save_db(DB_PATH, db)
    return {"message": "Источник удалён", "article": article}
