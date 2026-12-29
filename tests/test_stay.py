"""Staying signed in with the login cookie. No keys or internet needed."""

import importlib
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from starlette.applications import Starlette
from starlette.routing import Route
from starlette.testclient import TestClient
from streamlit.testing.v1 import AppTest
from streamlit.web.server.app_discovery import discover_asgi_app
from supabase_auth.errors import AuthApiError, AuthRetryableError

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from services import database, stay  # noqa: E402

USER = SimpleNamespace(id="u1", email="maya@example.com")


def client_with(token="token-one"):
    client = MagicMock()
    client.auth.get_session.return_value = SimpleNamespace(refresh_token=token)
    client.auth.refresh_session.return_value = SimpleNamespace(user=USER)
    client.auth.sign_in_with_password.return_value = SimpleNamespace(user=USER)
    return client


class CookieTests(unittest.TestCase):
    def setUp(self):
        stay._memory.clear()
        site = Starlette(routes=[Route(stay.PATH, stay.set_cookie, methods=["POST"])])
        self.site = TestClient(site, base_url="https://app.example.com")

    def swap(self, value, site=None):
        note = {"value": value, "done": False}
        stay._put("tickets", "ticket", note, 60, 10)
        reply = (site or self.site).post(stay.PATH, headers={stay.HEADER: "ticket"})
        return reply, note

    def test_cookie_is_locked_down(self):
        reply, note = self.swap("k.token-one")
        cookie = reply.headers["set-cookie"].lower()
        for rule in ("httponly", "secure", "samesite=strict", "max-age=2592000"):
            self.assertIn(rule, cookie)
        self.assertTrue(note["done"])
        self.assertNotIn("max-age", self.swap("s.token-one")[0].headers["set-cookie"].lower())
        self.assertIn("max-age=0", self.swap("")[0].headers["set-cookie"].lower())

    def test_tickets_work_once_and_not_for_long(self):
        self.swap("k.token-one")
        for headers in ({stay.HEADER: "ticket"}, {stay.HEADER: "guess"}, {}):
            reply = self.site.post(stay.PATH, headers=headers)
            self.assertEqual(reply.status_code, 403)
            self.assertNotIn("set-cookie", reply.headers)
        stay._put("tickets", "old", {"value": "k.x", "done": False}, 60, 10)
        with patch("services.stay.time.time", return_value=stay.time.time() + 61):
            reply = self.site.post(stay.PATH, headers={stay.HEADER: "old"})
        self.assertEqual(reply.status_code, 403)

    def test_works_without_https_on_this_computer_only(self):
        local = TestClient(self.site.app, base_url="http://localhost")
        self.assertNotIn("secure", self.swap("s.token-one", local)[0].headers["set-cookie"].lower())


class PageTests(unittest.TestCase):
    def setUp(self):
        stay._memory.clear()
        database.limiters.clear()

    def open(self, cookie, client):
        self.enterContext(patch("services.stay._cookie", return_value=cookie))
        self.enterContext(patch("services.database._new_client", return_value=client))
        app = AppTest.from_file(str(ROOT / "menu.py"), default_timeout=30).run()
        self.assertFalse(app.exception)
        return app

    def values(self):
        return [note["value"] for _, note in stay._memory()["tickets"].values()]

    def test_a_reload_signs_back_in_and_updates_the_cookie(self):
        client = client_with("token-two")
        app = self.open("k.token-one", client)
        client.auth.refresh_session.assert_called_once_with("token-one")
        self.assertEqual(app.session_state["user"]["email"], USER.email)
        self.assertEqual(self.values(), ["k.token-two"])
        page = "".join(str(element.proto) for element in app.main)
        self.assertNotIn("token-two", page)
        # A second tab shares the client, so the token is not used up twice.
        other = AppTest.from_file(str(ROOT / "menu.py"), default_timeout=30)
        with patch("services.stay._cookie", return_value="k.token-two"):
            other.run()
        self.assertIn("user", other.session_state)
        client.auth.refresh_session.assert_called_once()

    def test_bad_cookies_do_nothing(self):
        for cookie in ("", "token-one", "x.token-one", "k.short", "k.a b c d e f g h"):
            client = client_with()
            with self.subTest(cookie=cookie):
                self.assertNotIn("user", self.open(cookie, client).session_state)
                client.auth.refresh_session.assert_not_called()

    def test_ended_logins_are_removed_but_outages_are_not(self):
        ended = AuthApiError("no", 400, "refresh_token_not_found")
        wrong = AuthApiError("no", 400, "validation_failed")
        busy = AuthApiError("no", 429, "over_request_rate_limit")
        outage = AuthRetryableError("x", 0)
        for error, cleared in ((ended, [""]), (wrong, [""]), (busy, []), (outage, [])):
            stay._memory.clear()
            client = client_with()
            client.auth.refresh_session.side_effect = error
            with self.subTest(error=error):
                self.assertNotIn("user", self.open("k.token-one", client).session_state)
                self.assertEqual(self.values(), cleared)

    def test_sign_in_and_out(self):
        client = client_with()
        app = self.open("", client)
        app.switch_page("views/account.py").run()
        app.text_input[0].set_value("maya@example.com")
        app.text_input[1].set_value("password")
        app.checkbox[0].check()
        app.button[0].click().run()
        self.assertEqual(self.values()[-1], "k.token-one")
        self.assertIsNotNone(stay._find_client("token-one"))
        next(b for b in app.button if b.label == "Sign out").click().run()
        self.assertFalse(app.exception)
        self.assertNotIn("user", app.session_state)
        self.assertEqual(self.values()[-1], "")
        self.assertIsNone(stay._find_client("token-one"))
        client.auth.sign_out.assert_called_once()

    def test_signing_out_in_one_tab_ends_the_other(self):
        client = client_with()
        app = self.open("s.token-one", client)
        self.assertIn("user", app.session_state)
        client.auth.get_session.return_value = None
        app.run()
        self.assertNotIn("user", app.session_state)


class StartTests(unittest.TestCase):
    def test_app_py_answers_the_cookie_address(self):
        # Render starts app.py. Without this address, a reload signs people out.
        found = discover_asgi_app(ROOT / "app.py")
        self.assertEqual(found.import_string, "app:app")
        site = TestClient(importlib.import_module("app").app)
        self.assertEqual(site.post(stay.PATH).status_code, 403)  # Refused: no ticket

    def test_private_addresses_ask_visitors_to_sign_in(self):
        app = AppTest.from_file(str(ROOT / "menu.py"), default_timeout=30)
        with patch("streamlit.navigation") as navigation:
            app.run()
        pages = {p.url_path: p for group in navigation.call_args.args[0].values() for p in group}
        for name in ("import_resume", "profile", "proof", "progress", "startups", "drafts", "tracker"):
            with self.subTest(name=name):
                self.assertEqual(pages[name].visibility, "hidden")


if __name__ == "__main__":
    unittest.main()
