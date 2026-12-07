import logging
from pathlib import Path

from ..config import DB_PATH
from ..services import neuro as neuro_service
from ..services.parser import NoFreshPost
from ..services.telegram import send_telegram_message, test_connect
from ..storage import load_db

logger = logging.getLogger(__name__)


def _get_keywords(db_data: dict, category_id: str) -> list[str]:
    return [
        k["name"]
        for k in db_data.get("keywords", [])
        if k.get("name") and k.get("category_id") == category_id
    ]


def _get_sources(db_data: dict, category_id: str) -> list[str]:
    return [
        a["url"]
        for a in db_data.get("articles", [])
        if a.get("url") and a.get("category_id") == category_id
    ]


async def _generate_post(ai: dict, db_data: dict, category_id: str) -> str | None:
    """Генерирует пост по категории. Возвращает путь к файлу поста или None.

    None означает «пост не сгенерирован»: либо нет свежих постов (штатно),
    либо произошла ошибка (сеть, ИИ, источники) — текст ошибки напечатан.
    """
    path: str | None = None
    try:
        # neuro() возвращает путь к файлу с постом (или None, если не сгенерировал)
        path = neuro_service.neuro(
            model=ai.get("model_name", ""),
            keywords=_get_keywords(db_data, category_id),
            sources=_get_sources(db_data, category_id),
            api_key=ai.get("api_key", ""),
            base_url=ai.get("url", ""),
        )
        if not path:
            raise ValueError("ИИ не вернул файл с постом, публикация пропущена")

        # 1. Читаем пост
        with open(path, encoding="utf-8") as f:
            post = f.read()

        # 3. Здесь backend отправил бы пост в Telegram с parse_mode="HTML"
        print(post)

    except NoFreshPost:
        # Штатная ситуация, не ошибка: свежих постов нет, в Telegram ничего не отправляем.
        # Этот except должен стоять выше RuntimeError, потому что NoFreshPost его наследник.
        print("Свежих постов нет, публикация пропущена")
        return None
    except (ValueError, RuntimeError) as e:
        # ValueError: неверный вход. RuntimeError: сеть, ИИ, источники.
        # Текст ошибки понятный, его можно показать пользователю.
        print(f"Ошибка: {e}")
        return None
    except OSError as e:
        # Файл не открылся/не прочитался — это не ValueError/RuntimeError
        print(f"Ошибка чтения файла поста: {e}")
        return None

    return path


async def generate_and_send_post(category_id: str) -> dict:
    """Создаёт пост и отправляет его в Telegram. Возвращает результат.

    ValueError: неверный вход (нет category_id, не настроен Telegram).
    RuntimeError: сеть, Telegram, ИИ, источники.
    NoFreshPost: свежих постов нет (штатная ситуация, публиковать нечего).
    """
    if not category_id:
        raise ValueError("Id категории не указан")

    db_data = load_db(DB_PATH)
    ai = db_data.get("ai", {})
    bot_token = db_data.get("telegram_bot_api")
    chat_id = db_data.get("telegram_chat_id")

    if not bot_token or not chat_id:
        raise ValueError("Telegram не настроен: нет bot_token или chat_id")

    # Проверяем подключение до генерации: не тратим деньги на ИИ зря
    try:
        await test_connect(bot_token)
    except Exception as e:
        raise RuntimeError(f"Не удалось подключиться к Telegram: {e}") from e

    # _generate_post сам ловит NoFreshPost/ValueError/RuntimeError и возвращает None
    post_path = await _generate_post(ai, db_data, category_id)
    if post_path is None:
        raise RuntimeError("Пост не сгенерирован (нет свежих постов или ошибка ИИ)")

    try:
        post_html = Path(post_path).read_text(encoding="utf-8")
    except OSError as e:
        raise RuntimeError(f"Не удалось прочитать файл поста {post_path}: {e}") from e

    telegram_response = await send_telegram_message(post_html, chat_id, bot_token)

    return {
        "post_path": post_path,
        "post": post_html,
        "telegram": telegram_response,
    }
