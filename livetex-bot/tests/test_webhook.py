import asyncio
import json
import unittest
from pathlib import Path
from unittest.mock import patch

import httpx
from pydantic import ValidationError

from bot.app import create_app
from bot.config import Settings

EXAMPLES = Path(__file__).resolve().parents[1] / "examples"
SECRET = {"X-Webhook-Secret": "test-key"}


def sample(name="text"):
    return json.loads((EXAMPLES / f"{name}.json").read_text(encoding="utf-8"))


def config(**kwargs):
    values = dict(dry_run=False, token="test-token", webhook_secret="test-key",
                  base_url="https://bot-api.livetex.ru", group_id="44", operator_id="")
    return Settings(_env_file=None, **(values | kwargs))


class WebhookTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.calls = []
        self.status = 200

        async def mock_api(request):
            self.calls.append(request)
            await asyncio.sleep(0)
            if self.status == 0:
                raise httpx.ReadTimeout("timeout")
            return httpx.Response(self.status, text="private details")

        app = create_app(config(), transport=httpx.MockTransport(mock_api))
        await self.enterAsyncContext(app.router.lifespan_context(app))
        self.web = await self.enterAsyncContext(httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://local",
        ))

    async def post(self, event):
        return await self.web.post("/webhook", headers=SECRET, json=event)

    async def test_greeting(self):
        response = await self.web.get("/webhook?channelId=101", headers=SECRET)
        self.assertEqual(response.status_code, 200)
        self.assertIn("operator", [b["payload"] for b in response.json()["buttons"]])
        self.assertTrue(response.json()["showInput"])
        self.assertFalse(self.calls)

    async def test_secret_on_both_methods(self):
        self.assertEqual((await self.web.get("/webhook?channelId=101")).status_code, 403)
        response = await self.web.post("/webhook", json=sample(),
                                       headers={"X-Webhook-Secret": "wrong"})
        self.assertEqual(response.status_code, 403)
        self.assertFalse(self.calls)

    async def test_text(self):
        response = await self.post(sample())
        self.assertEqual((response.status_code, response.json()), (200, {}))
        call, = self.calls
        self.assertEqual(call.headers["Bot-Api-Token"], "test-token")
        self.assertNotIn("X-Webhook-Secret", call.headers)
        self.assertEqual(str(call.url), "https://bot-api.livetex.ru/v1/channel/101/visitor/202/text")
        self.assertIn("notice", json.loads(call.content))

    async def test_button_and_command(self):
        for event in (sample("button"), sample() | {"text": " ОПЕРАТОР "}):
            self.assertEqual((await self.post(event)).status_code, 200)
            self.assertEqual(self.calls[-1].url.path, "/v1/channel/101/visitor/202/route")
            self.assertEqual(json.loads(self.calls[-1].content), {"groupId": "44"})
        self.assertEqual(len(self.calls), 2)

    async def test_file(self):
        self.assertEqual((await self.post(sample("file"))).status_code, 200)
        call, = self.calls
        self.assertTrue(call.url.path.endswith("/text"))
        self.assertIn("1", json.loads(call.content)["text"])

    async def test_service_events(self):
        for name in ("GroupCreated", "OperatorDeleted", "ChannelChanged", "FutureEvent"):
            response = await self.post({"type": name, "id": name})
            self.assertEqual(response.status_code, 200)
        event = sample()
        event.pop("text")
        event["type"] = "ConversationAttributesChanged"
        self.assertEqual((await self.post(event)).status_code, 200)
        self.assertEqual(self.calls, [])

    async def test_bad_data_not_treated_as_unknown_event(self):
        for event in ({"type": "VisitorTextSent", "id": "bad"},
                      sample() | {"channelId": ".."}, sample() | {"visitorId": ""},
                      sample() | {"type": "VisitorButtonPressed"}, {}):
            response = await self.post(event)
            self.assertEqual(response.status_code, 422)
            self.assertNotIn("Привет", response.text)
        self.assertFalse(self.calls)

    async def test_concurrent_and_late_duplicate(self):
        results = await asyncio.gather(*(self.post(sample()) for _ in range(10)))
        self.assertTrue(all(r.status_code == 200 for r in results))
        self.assertEqual((await self.post(sample())).status_code, 200)
        self.assertEqual(len(self.calls), 1)
        with patch("bot.app.monotonic", return_value=float("inf")):
            self.assertEqual((await self.post(sample())).status_code, 200)
        self.assertEqual(len(self.calls), 2)

    async def test_failure_is_not_cached(self):
        with self.assertLogs("uvicorn.error", level="WARNING") as logs:
            for self.status, expected in [(503, 502), (302, 502), (0, 504), (204, 200)]:
                response = await self.post(sample())
                self.assertEqual(response.status_code, expected)
                self.assertNotIn("private details", response.text)
        self.assertNotIn("test-token", str(logs.output))
        self.assertNotIn("private details", str(logs.output))
        self.assertEqual(len(self.calls), 4)

    async def test_dry_run(self):
        app = create_app(config(dry_run=True, webhook_secret="", token=""))
        async with app.router.lifespan_context(app):
            async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app),
                                         base_url="http://local") as web:
                with patch("httpx.AsyncHTTPTransport.handle_async_request",
                           side_effect=AssertionError("network")):
                    self.assertTrue((await web.get("/health")).json()["dry_run"])
                    self.assertEqual((await web.post("/webhook", json=sample())).status_code, 200)

    def test_bad_live_config(self):
        with self.assertRaises(ValidationError):
            config(token="")
        with self.assertRaises(ValidationError):
            config(base_url="http://example.org")
