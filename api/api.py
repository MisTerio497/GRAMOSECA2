import asyncio
import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from .config import PORT
from .routers import ai, articles, categories, keywords, prompt, telegram
from .routers import scheduler as scheduler_router
from .services.post import generate_and_send_post
from .services.scheduler import is_time_to_post

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

POLL_INTERVAL = 30  # секунд между проверками
_last_triggered_key: str | None = None  # чтобы не публиковать дважды в одну минуту


async def scheduler_loop():
    global _last_triggered_key

    while True:
        try:
            result = is_time_to_post()
            if result.get("should_post"):
                key = f"{result.get('current_day')}_{result.get('current_time')}"
                if key != _last_triggered_key:
                    _last_triggered_key = key
                    logger.info("[Scheduler] публикация: %s", result.get("matched"))
                    try:
                        res = await generate_and_send_post(
                            str(result.get("category_id"))
                        )
                        logger.info("[Scheduler] готово: %s", res["post_path"])
                    except Exception:
                        logger.exception("[Scheduler] ошибка публикации")
                # else: уже публиковали в эту минуту — пропускаем
        except Exception:
            logger.exception("[Scheduler] непредвиденная ошибка цикла")

        await asyncio.sleep(POLL_INTERVAL)


@asynccontextmanager
async def lifespan(app: FastAPI):
    task = asyncio.create_task(scheduler_loop())
    logger.info("[Scheduler] цикл запущен")
    try:
        yield
    finally:
        task.cancel()
        try:
            await task
        except asyncio.CancelledError:
            pass
        logger.info("[Scheduler] цикл остановлен")


app = FastAPI(lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://localhost:8000",
        "http://127.0.0.1:8000",
    ],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(articles.router)
app.include_router(keywords.router)
app.include_router(prompt.router)
app.include_router(categories.router)
app.include_router(ai.router)
app.include_router(telegram.router)
app.include_router(scheduler_router.router)
