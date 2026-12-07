from fastapi import APIRouter

from ..config import DB_PATH
from ..schemas import PromptRequest
from ..storage import load_db, save_db

router = APIRouter(prefix="/prompt", tags=["prompt"])


@router.get("")
async def get_prompt():
    db = load_db(DB_PATH)
    return {"instruction": db.get("instruction", "")}


@router.put("")
async def set_prompt(data: PromptRequest):
    db = load_db(DB_PATH)
    db["instruction"] = data.instruction
    save_db(DB_PATH, db)
    return {"message": "Промт успешно изменён", "instruction": data.instruction}
