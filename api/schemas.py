from pydantic import BaseModel, Field


class ArticleServer(BaseModel):
    id: str
    name: str
    url: str
    category_id: str


class ArticleClient(BaseModel):
    name: str
    url: str
    category_id: str


class TelegramMessage(BaseModel):
    text: str


class PromptRequest(BaseModel):
    instruction: str


class KeywordServer(BaseModel):
    id: str
    name: str
    category_id: str


class KeywordClient(BaseModel):
    name: str
    category_id: str


class CategoryClient(BaseModel):
    name: str
    type: int


class CategoryServer(BaseModel):
    id: str
    name: str
    type: int


class TelegramBotSettingsUpdate(BaseModel):
    telegram_bot_api: str | None = None
    telegram_chat_id: str | None = None


class AISettingsUpdate(BaseModel):
    url: str | None = None
    model_name: str | None = None
    api_key: str | None = None


class ScheduleUpdate(BaseModel):
    schedule: str | None = None


class ScheduleItemInClient(BaseModel):
    day: str = Field(
        min_length=1, description="пн…вс, полное имя, будни, выходные, каждый день, *"
    )
    time: str = Field(min_length=1, description="HH:MM, например 09:30")
    category_id: str


class ScheduleItemInServer(BaseModel):
    day: str = Field(
        min_length=1, description="пн…вс, полное имя, будни, выходные, каждый день, *"
    )
    time: str = Field(min_length=1, description="HH:MM, например 09:30")
    id: str | None = Field(default=None, description="если не задан — сгенерируется")
    category_id: str
