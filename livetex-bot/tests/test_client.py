import json
import unittest

import httpx

from bot.client import LiveTex


class ClientTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.calls = []

        def capture(req):
            self.assertEqual(req.headers["Bot-Api-Token"], "token")
            self.calls.append((req.method, req.url.raw_path.decode(), json.loads(req.content or "null")))
            return httpx.Response(200, json=[{"id": "42"}])

        http = await self.enterAsyncContext(httpx.AsyncClient(
            base_url="https://example.org/prefix/", transport=httpx.MockTransport(capture),
        ))
        self.api = LiveTex(http, "token")
        self.visitor = self.api.visitor("1", "2")

    async def test_lists_and_reset(self):
        for method in (self.api.channels, self.api.groups, self.api.operators):
            self.assertEqual(await method(), [{"id": "42"}])
        await self.api.invalidate_settings("a/b")
        self.assertEqual(self.calls, [
            ("GET", "/prefix/v1/channels", None),
            ("GET", "/prefix/v1/groups", None),
            ("GET", "/prefix/v1/operators", None),
            ("POST", "/prefix/v1/channel/a%2Fb/invalidateSettings", {}),
        ])

    async def test_paths_and_buttons(self):
        buttons = [{"type": "linkButton", "url": "https://example.org", "newtab": True}]
        await self.api.visitor("a/b", "я ?#%").send_text("Сайт", buttons=buttons, show_input=False)
        self.assertEqual(self.calls, [
            ("POST", "/prefix/v1/channel/a%2Fb/visitor/%D1%8F%20%3F%23%25/text",
             {"text": "Сайт", "buttons": buttons, "showInput": False}),
        ])

    async def test_visitor_actions(self):
        attrs = [{"name": "order", "value": "A1", "hidden": True}]
        url = "https://example.org/info.pdf"
        await self.visitor.send_file(url)
        await self.visitor.set_attributes(attributes=attrs, visitor_name="Анна")
        await self.visitor.route()
        await self.visitor.route(group_id="3", operator_id="4")
        await self.visitor.route_to_offline("a@example.org", "Вопрос", operator_id="5")
        with self.assertRaises(ValueError):
            await self.visitor.route_to_offline("", "Вопрос")
        path = "/prefix/v1/channel/1/visitor/2/"
        self.assertEqual(self.calls, [
            ("POST", path + "file", {"file": url}),
            ("POST", path + "attributes", {"attributes": attrs, "visitorName": "Анна"}),
            ("POST", path + "route", {}),
            ("POST", path + "route", {"groupId": "3", "operatorId": "4"}),
            ("POST", path + "routeToOffline", {"operatorId": "5", "visitorEmail": "a@example.org",
                                             "messageToOperator": "Вопрос"}),
        ])
