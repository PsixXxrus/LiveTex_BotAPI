"""Асинхронный клиент Bot API. HTTP-соединениями управляет вызывающий код."""
from typing import Any
from urllib.parse import quote

import httpx

Json = dict[str, Any]


def segment(value: str) -> str:
    if not value.strip() or value in {".", ".."}:
        raise ValueError("Некорректный идентификатор")
    return quote(value, safe="")


def target(group_id: str | None, operator_id: str | None) -> Json:
    return {k: v for k, v in (("groupId", group_id), ("operatorId", operator_id)) if v}


class LiveTex:
    def __init__(self, http: httpx.AsyncClient, token: str):
        self.http = http
        self._headers = {"Bot-Api-Token": token}

    async def _list(self, name: str) -> list[Json]:
        response = await self.http.get(
            f"v1/{name}", headers=self._headers, follow_redirects=False,
        )
        response.raise_for_status()
        return response.json()

    async def channels(self) -> list[Json]:
        return await self._list("channels")

    async def groups(self) -> list[Json]:
        return await self._list("groups")

    async def operators(self) -> list[Json]:
        return await self._list("operators")

    async def _post(self, path: str, data: Json) -> None:
        response = await self.http.post(
            path, headers=self._headers, json=data, follow_redirects=False,
        )
        response.raise_for_status()  # Успешный POST может вернуть пустое тело.

    async def invalidate_settings(self, channel_id: str) -> None:
        await self._post(f"v1/channel/{segment(channel_id)}/invalidateSettings", {})

    def visitor(self, channel_id: str, visitor_id: str) -> "Visitor":
        return Visitor(self, channel_id, visitor_id)


class Visitor:
    def __init__(self, api: LiveTex, channel_id: str, visitor_id: str):
        self.api = api
        self.path = f"v1/channel/{segment(channel_id)}/visitor/{segment(visitor_id)}"

    async def send_text(self, text: str, *, buttons: list[Json] | None = None,
                        notice: str | None = None, show_input: bool = True) -> None:
        body: Json = {"text": text, "showInput": show_input}
        if buttons is not None:
            body["buttons"] = buttons
        if notice is not None:
            body["notice"] = notice
        await self.api._post(f"{self.path}/text", body)

    async def send_file(self, url: str, *, text: str | None = None) -> None:
        body = {"file": url}
        if text is not None:
            body["text"] = text
        await self.api._post(f"{self.path}/file", body)

    async def set_attributes(self, *, attributes: list[Json] | None = None,
                             visitor_name: str | None = None) -> None:
        body: Json = {}
        if attributes is not None:
            body["attributes"] = attributes
        if visitor_name is not None:
            body["visitorName"] = visitor_name
        await self.api._post(f"{self.path}/attributes", body)

    async def route(self, *, group_id: str | None = None,
                    operator_id: str | None = None) -> None:
        await self.api._post(f"{self.path}/route", target(group_id, operator_id))

    async def route_to_offline(self, visitor_email: str, message_to_operator: str, *,
                               group_id: str | None = None,
                               operator_id: str | None = None) -> None:
        if not visitor_email.strip() or not message_to_operator.strip():
            raise ValueError("Для офлайн-заявки нужны email и сообщение")
        body = target(group_id, operator_id)
        body.update(visitorEmail=visitor_email, messageToOperator=message_to_operator)
        await self.api._post(f"{self.path}/routeToOffline", body)
