"""Здесь меняются приветствие, команды и сценарии диалога."""
from .client import Json, LiveTex
from .config import Settings
from .events import ButtonPressed, FileSent, TextSent, WebhookEvent

BUTTONS = [
    {"type": "textButton", "label": "Помощь", "payload": "help"},
    {"type": "textButton", "label": "Оператор", "payload": "operator"},
]
NOTICE = "Напишите «помощь» или «оператор»."


def greeting(channel_id: str) -> Json:
    # Здесь можно выбрать разные настройки по channel_id.
    return {
        "headText": "Чат поддержки",
        "botName": "Помощник",
        "text": "Здравствуйте! Чем помочь?",
        "buttons": BUTTONS,
        "showInput": True,
    }


async def handle(event: WebhookEvent, api: LiveTex, settings: Settings) -> None:
    if not isinstance(event, (TextSent, ButtonPressed, FileSent)):
        # Точка расширения для атрибутов, групп, операторов, каналов и их связей.
        # Не отвечаем на изменения атрибутов, чтобы не вызвать цикл.
        return

    visitor = api.visitor(event.channelId, event.visitorId)
    if isinstance(event, FileSent):
        # Не загружаем файлы и не открываем ссылки от посетителя.
        await visitor.send_text(f"Получено файлов: {len(event.files)}. " + NOTICE)
        return

    if isinstance(event, ButtonPressed):
        command = event.payload
    else:
        command = event.text.strip().casefold()

    if command in {"operator", "/operator", "оператор"}:
        await visitor.route(group_id=settings.group_id, operator_id=settings.operator_id)
    elif command in {"help", "/help", "помощь"}:
        await visitor.send_text(
            "Я могу принять файл или перевести чат на сотрудника. "
            "Чтобы вызвать сотрудника, напишите «оператор».",
            buttons=BUTTONS, show_input=True,
        )
    else:
        await visitor.send_text("Выберите действие.", buttons=BUTTONS, notice=NOTICE)
