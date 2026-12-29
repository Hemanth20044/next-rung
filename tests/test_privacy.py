"""Checks that personal data stays private. No keys or internet needed.

tests/database/rls.test.mjs goes further and tries to break the database rules.
"""

import re
import sys
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

import httpx2
from google.genai import errors
from streamlit.testing.v1 import AppTest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from services import ai, database, limits, password_reset  # noqa: E402

SQL = "\n".join(p.read_text(encoding="utf-8") for p in sorted(ROOT.glob("database/*.sql")))
TABLES = re.findall(r"create table public\.(\w+)", SQL)
PUBLIC_PAGES = ("home", "demo", "account", "privacy", "find_jobs", "job_match", "resume")
PRIVATE_PAGES = ("import_resume", "profile", "proof", "progress", "drafts", "startups", "tracker")


def open_app(**state):
    app = AppTest.from_file(str(ROOT / "menu.py"), default_timeout=30)
    for name, value in state.items():
        app.session_state[name] = value
    return app.run()


class DatabaseRuleTests(unittest.TestCase):
    def test_every_table_is_locked_to_its_owner(self):
        self.assertGreaterEqual(len(TABLES), 5)
        for table in TABLES:
            with self.subTest(table=table):
                self.assertIn(f"alter table public.{table} enable row level security", SQL)
                self.assertRegex(SQL, rf"revoke all on [^;]*public\.{table}\b[^;]*from anon")
                body = SQL.split(f"create table public.{table} (")[1].split("\n);")[0]
                self.assertRegex(body, r"user_id uuid not null default auth\.uid\(\)")
                self.assertIn("references auth.users (id) on delete cascade", body)

    def test_every_policy_checks_the_owner(self):
        policies = re.findall(r"create policy .*?;", SQL, re.S)
        self.assertGreaterEqual(len(policies), 3 * len(TABLES))
        for policy in policies:
            with self.subTest(policy=policy[:60]):
                self.assertIn("to authenticated", policy)
                self.assertIn("(select auth.uid()) = user_id", policy)

    def test_visitors_are_never_granted_anything(self):
        for grant in re.findall(r"^grant .*?;", SQL, re.S | re.M):
            self.assertNotRegex(grant, r"\b(anon|public)\b(?!\.)")

    def test_delete_my_data_covers_every_table(self):
        client = MagicMock()
        with (
            patch("services.database._signed_in_client", return_value=client),
            patch("services.database.current_user", return_value={"id": "me"}),
            patch("services.database._run", return_value=[]),
        ):
            database.delete_all_items()
        used = {call.args[0] for call in client.table.call_args_list}
        self.assertEqual(used, set(TABLES))

    def test_the_app_never_chooses_the_owner(self):
        client = MagicMock()
        requirement = {"category": "skills", "title": "x", "details": "", "user_id": "other"}
        with (
            patch("services.database._signed_in_client", return_value=client),
            patch("services.database._run", return_value=[]),
        ):
            database.save_items([requirement])
            database.add_proof("project", "x", "", None, False)
            database.save_match("job", "x", "pdf", [])
            database.save_job_check("job", "f", [])
        self.assertEqual(client.table().insert.call_count, 4)
        self.assertNotIn("user_id", str(client.table().insert.call_args_list))


class RememberedReadTests(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch("services.database.st")).session_state = {}
        self.login = self.enterContext(patch("services.database._signed_in_client"))
        self.login.return_value = MagicMock()
        self.query = self.enterContext(patch("services.database._run"))
        self.query.side_effect = lambda query: [{"id": "1"}]

    def test_reads_are_reused_until_something_changes(self):
        database.list_proof()[0]["id"] = "edited by a page"
        self.assertEqual(database.list_proof(), [{"id": "1"}])
        self.assertEqual(self.query.call_count, 1)
        database.delete_proof("1")
        database.list_proof()
        self.assertEqual(self.query.call_count, 3)

    def test_a_failed_change_also_clears_reads(self):
        database.list_proof()
        self.query.side_effect = database.DatabaseError("lost connection")
        with self.assertRaises(database.DatabaseError):
            database.delete_proof("1")
        self.query.side_effect = lambda query: []
        self.assertEqual(database.list_proof(), [])

    def test_reads_get_old(self):
        database.list_proof()
        later = database.time.monotonic() + database.READ_SECONDS + 1
        with patch("services.database.time.monotonic", return_value=later):
            database.list_proof()
        self.assertEqual(self.query.call_count, 2)

    def test_another_login_never_sees_them(self):
        database.list_proof()
        self.login.return_value = MagicMock()
        self.query.side_effect = lambda query: []
        self.assertEqual(database.list_proof(), [])

    def test_an_ended_login_sees_nothing(self):
        database.list_proof()
        self.login.side_effect = database.DatabaseError("ended")
        with self.assertRaises(database.DatabaseError):
            database.list_proof()


class VisitorTests(unittest.TestCase):
    def test_private_pages_do_not_exist_for_visitors(self):
        app = open_app()
        for page in PRIVATE_PAGES:
            with self.subTest(page=page), self.assertRaises(ValueError):
                app.switch_page(f"views/{page}.py")

    def test_public_pages_touch_no_services(self):
        with (
            patch("google.genai.Client") as gemini,
            patch("services.database.create_client") as supabase,
        ):
            app = open_app()
            for page in PUBLIC_PAGES:
                with self.subTest(page=page):
                    app.switch_page(f"views/{page}.py").run()
                    self.assertFalse(app.exception)
            gemini.assert_not_called()
            supabase.assert_not_called()

    def test_visitors_cannot_use_ai(self):
        with (
            patch("services.ai.get_secret", return_value="key"),
            patch("services.ai.current_user", return_value=None),
            patch("google.genai.Client") as gemini,
            self.assertRaisesRegex(ai.AIError, "Sign in"),
        ):
            ai.review_resume("text", "job")
        gemini.assert_not_called()

    def test_sample_works_for_visitors(self):
        app = open_app().switch_page("views/demo.py").run()
        self.assertEqual(app.metric[0].value, "60 / 100")
        app.pills[0].set_value(["Tableau project", "SQL certificate"]).run()
        self.assertFalse(app.exception)
        self.assertEqual(app.metric[0].value, "75 / 100")


class SessionTests(unittest.TestCase):
    def test_people_do_not_share_a_session(self):
        first = open_app(user={"id": "1", "email": "one@example.com"})
        second = open_app(user={"id": "2", "email": "two@example.com"})
        visitor = open_app()
        for app, email in ((first, "one"), (second, "two")):
            app.switch_page("views/account.py").run()
            self.assertIn(email, app.text[0].value)
        self.assertNotIn("user", visitor.session_state)

    def test_login_is_never_cached_for_everyone(self):
        source = (ROOT / "services/database.py").read_text(encoding="utf-8")
        self.assertNotRegex(source, r"@st\.cache")

    def test_every_page_that_uses_ai_says_so(self):
        for path in ROOT.glob("views/*.py"):
            source = path.read_text(encoding="utf-8")
            sends = re.search(
                r"\b(review_resume|extract_resume|compare_job|recheck_requirements|"
                r"draft_application|check_job|find_startups|draft_cold_email)\(",
                source,
            )
            if sends:
                with self.subTest(page=path.name):
                    self.assertIn("st.caption(AI_NOTE)", source)


class LimitTests(unittest.TestCase):
    def test_limits(self):
        limiter = limits.Limiter(2, limits.HOUR, "Stop.")
        with patch("services.limits.time.time", return_value=1_000_000) as clock:
            limiter.use("a")
            limiter.use("a")
            with self.assertRaisesRegex(limits.LimitError, "Stop. Try again in 6[01] min"):
                limiter.use("a")
            limiter.use("b")
            limiter.clear("a")
            limiter.use("a")
            limiter.use("a")
            clock.return_value += limits.HOUR + 1
            limiter.use("a")

    def test_ai_has_a_limit_for_everyone_together(self):
        few = {
            "ai": limits.Limiter(5, limits.HOUR, "You."),
            "ai_everyone": limits.Limiter(2, limits.DAY, "All."),
        }
        with patch("services.limits.limiters", return_value=few):
            limits.use_ai("a")
            limits.use_ai("b")
            with self.assertRaisesRegex(limits.LimitError, "All"):
                limits.use_ai("c")

    def ask(self, *outcomes):
        """Ask once. Return the answer or error, and the models that were tried."""
        with (
            patch("services.ai.get_secret", return_value="key"),
            patch("services.ai.current_user", return_value={"id": "t"}),
            patch("services.ai.use_ai") as counted,
            patch("google.genai.Client") as gemini,
            self.assertLogs("services.ai") as logs,
        ):
            ai.log.warning("start")  # assertLogs needs at least one line.
            generate = gemini.return_value.models.generate_content
            generate.side_effect = outcomes
            try:
                answer = ai.review_resume("my private resume", "job")
            except ai.AIError as error:
                answer = str(error)
        counted.assert_called_once()
        self.assertNotIn("private", str(logs.output))
        return answer, [call.kwargs["model"] for call in generate.call_args_list]

    def test_busy_models_are_skipped(self):
        first, second, third = ai.GEMINI_MODELS[:3]
        good = MagicMock(text="ready")
        busy = [errors.APIError(code, {}) for code in (503, 429)]
        ai._resting.clear()
        self.assertEqual(self.ask(*busy, good), ("ready", [first, second, third]))
        self.assertEqual(self.ask(good), ("ready", [third]))  # Still resting
        ai._resting.clear()
        slow = httpx2.ReadTimeout("slow")
        self.assertEqual(self.ask(slow, MagicMock(text=""), good)[1], [first, second, third])
        ai._resting.clear()
        self.assertEqual(self.ask(good), ("ready", [first]))

    def test_problems_are_explained(self):
        ai._resting.clear()
        busy = [errors.APIError(503, {})] * len(ai.GEMINI_MODELS)
        for _ in range(2):  # When all are resting, they are still tried.
            answer, tried = self.ask(*busy)
            self.assertIn("very busy", answer)
            self.assertEqual(tried, ai.GEMINI_MODELS)
        ai._resting.clear()
        answer, tried = self.ask(errors.APIError(403, {}))
        self.assertIn("GEMINI_API_KEY", answer)
        self.assertEqual(len(tried), 1)  # Another model would not help.

    def test_bad_supabase_details_are_explained(self):
        for url in ("not a url", "https://"):
            values = {"SUPABASE_URL": url, "SUPABASE_KEY": "sb_publishable_x"}
            with (
                self.subTest(url=url),
                patch("services.database.get_secret", side_effect=values.get),
                self.assertRaises(database.DatabaseError),
            ):
                database.sign_in("a@example.com", "password")


class Refusal(database.AuthError):
    def __init__(self, code):
        super().__init__("no", code)


class AccountTests(unittest.TestCase):
    def setUp(self):
        limits.limiters.clear()
        password_reset.waiting.clear()
        self.client = MagicMock()
        for target in ("services.database._new_client", "services.password_reset._new_client"):
            patcher = patch(target, return_value=self.client)
            patcher.start()
            self.addCleanup(patcher.stop)

    def test_wrong_passwords_pause_that_account_only(self):
        attempt = self.client.auth.sign_in_with_password
        attempt.side_effect = Refusal("invalid_credentials")
        for _ in range(5):
            with self.assertRaisesRegex(database.DatabaseError, "do not match"):
                database._check_password("Me@example.com", "wrong")
        attempt.side_effect = None
        with self.assertRaisesRegex(database.DatabaseError, "Too many"):
            database._check_password("me@example.com ", "right")
        self.assertEqual(attempt.call_count, 5)
        database._check_password("other@example.com", "right")
        self.assertNotIn("example.com", str(limits.limiters()["passwords"].used))

    def test_reset_link_works_once_and_cleans_the_address(self):
        password_reset.send_link("me@example.com", "https://app.example.com/account?x=1")
        back = self.client.auth.reset_password_for_email.call_args.args[1]["redirect_to"]
        self.assertTrue(back.startswith("https://app.example.com/?reset="))
        link_id = back.split("=")[1]

        def visit():
            app = AppTest.from_file(str(ROOT / "menu.py"), default_timeout=30)
            app.query_params["reset"] = link_id
            app.query_params["code"] = "from-email"
            return app.run()

        app = visit()
        self.assertFalse(app.exception)
        self.assertEqual(app.title[0].value, "Choose a new password")
        self.assertNotIn("reset", app.query_params)
        app.text_input[0].set_value("long enough")
        app.text_input[1].set_value("different one")
        app.button[0].click().run()
        self.client.auth.update_user.assert_not_called()
        app.text_input[1].set_value("long enough")
        app.button[0].click().run()
        self.client.auth.update_user.assert_called_once_with({"password": "long enough"})
        self.assertNotIn("recovery", app.session_state)

        again = visit()
        self.assertIn("already used", again.error[0].value)
        self.assertNotIn("recovery", again.session_state)

    def test_reset_never_reveals_who_has_an_account(self):
        app = open_app().switch_page("views/account.py").run()
        app.segmented_control[0].set_value("Forgot password").run()
        app.text_input[0].set_value("nobody@example.com")
        with patch("services.password_reset.send_link"):
            next(b for b in app.button if "reset link" in b.label).click().run()
        self.assertIn("If that address has an account", app.success[0].value)

    def test_deleting_an_account_needs_the_password(self):
        user = {"id": "me", "email": "me@example.com"}
        self.client.auth.sign_in_with_password.side_effect = Refusal("invalid_credentials")
        with (
            patch("services.database._signed_in_client", return_value=self.client),
            patch("services.database.current_user", return_value=user),
        ):
            with self.assertRaises(database.DatabaseError):
                database.delete_account("wrong")
            self.client.rpc.assert_not_called()
            self.client.auth.sign_in_with_password.side_effect = None
            database.delete_account("right")
        self.client.rpc.assert_called_once_with("delete_my_account")

    def test_ai_text_is_shown_without_formatting(self):
        source = (ROOT / "views/resume.py").read_text(encoding="utf-8")
        self.assertIn("st.text(notes)", source)


class SecretTests(unittest.TestCase):
    def test_keys_stay_out_of_shared_files(self):
        ignored = (ROOT / ".gitignore").read_text(encoding="utf-8").splitlines()
        self.assertIn(".streamlit/secrets.toml", ignored)
        looks_real = re.compile(
            r"AIza[\w-]{30}|AQ\.[\w-]{30}|sb_(secret|publishable)_[\w-]{20}|"
            r"eyJ[\w-]{20,}\.[\w-]{20,}|[0-9a-f]{10}msh[0-9a-f]{15}"
        )
        folders = ("", "services/", "views/", "tests/", "database/", ".streamlit/")
        for folder in folders:
            for path in ROOT.glob(f"{folder}*"):
                if path.is_file() and path.name != "secrets.toml":
                    with self.subTest(file=path.name):
                        text = path.read_text(encoding="utf-8", errors="ignore")
                        self.assertIsNone(looks_real.search(text))


if __name__ == "__main__":
    unittest.main()
