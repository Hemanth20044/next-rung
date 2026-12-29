"""Project links, experience dates and the startup finder. No keys or internet."""

import json
import sys
import unittest
from datetime import date
from pathlib import Path
from unittest.mock import MagicMock, patch

import pymupdf
from streamlit.testing.v1 import AppTest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import components  # noqa: E402, F401  (loaded early so tests can patch it)
from services import ai, database, details, startups  # noqa: E402
from services.match import profile_lines  # noqa: E402
from services.pdf import read_links  # noqa: E402


def open_page(view, **state):
    app = AppTest.from_file(str(ROOT / "menu.py"), default_timeout=30)
    app.session_state["user"] = {"id": "user-1", "email": "a@example.com"}
    for name, value in state.items():
        app.session_state[name] = value
    app.run()
    return app.switch_page(view).run()


def click(app, label):
    next(b for b in app.button if b.label == label).click().run()


class DetailTests(unittest.TestCase):
    def test_links(self):
        self.assertEqual(details.clean_url(" github.com/me/x "), "https://github.com/me/x")
        self.assertEqual(details.clean_url(""), "")
        for bad in ("javascript:alert(1)", "nonsense", "https://a b.com", "https://u:p@x.com"):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                details.clean_url(bad)

    def test_dates(self):
        for typed in ("2024-06", "Jun 2024", "june 2024", "06/2024"):
            self.assertEqual(details.clean_date(typed), "2024-06")
        self.assertEqual(details.clean_date("2024"), "2024")
        self.assertEqual(details.clean_date("Now", is_end=True), "present")
        for bad in ("present", "2024-13", "last year"):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                details.clean_date(bad)

    def test_duration(self):
        today = date(2026, 12, 28)

        def line(start, end):
            return details.date_line({"start_date": start, "end_date": end}, today)

        self.assertEqual(line("2024-06", "2025-08"), "Jun 2024 to Aug 2025 (1 yr 3 mos)")
        self.assertEqual(line("2026-12", "present"), "Dec 2026 to Present (1 mo)")
        self.assertEqual(line("2024-01", "2025-12"), "Jan 2024 to Dec 2025 (2 yrs)")
        self.assertEqual(line("2022", "2024"), "2022 to 2024")  # Too vague to count
        self.assertEqual(line("2022", None), "Started 2022")
        self.assertEqual(line("", ""), "")

    def test_dates_must_be_in_order(self):
        for start, end in (("2025", "2024"), ("2024-06", "2024-05"), ("", "2024")):
            with self.subTest(start=start), self.assertRaises(ValueError):
                details.clean_extras("experience", {"start_date": start, "end_date": end})
        details.clean_extras("experience", {"start_date": "2024-06", "end_date": "2024"})

    def test_profile_lines_include_them(self):
        items = [
            {"category": "projects", "title": "App", "details": "Built it", "live_url": "https://a.com"},
            {"category": "experience", "title": "Tutor", "details": "", "start_date": "2022", "end_date": "2023"},
        ]
        self.assertEqual(
            profile_lines(items),
            ["Projects: App", "Live link: https://a.com", "Built it", "Experience: Tutor", "2022 to 2023"],
        )


class ReadingTests(unittest.TestCase):
    def test_hidden_pdf_links_are_found(self):
        with pymupdf.open() as document:
            page = document.new_page()
            page.insert_text((72, 72), "Bird app  Code")
            for uri in ("https://github.com/me/bird", "mailto:me@example.com"):
                page.insert_link(
                    {"kind": pymupdf.LINK_URI, "from": pymupdf.Rect(72, 60, 160, 76), "uri": uri}
                )
            data = document.tobytes()
        self.assertEqual(read_links(data), ["Bird app Code -> https://github.com/me/bird"])
        self.assertEqual(read_links(b"broken"), [])

    def test_invented_links_and_dates_are_dropped(self):
        job = {"title": "Tutor", "details": ""}
        answer = {
            "education": [],
            "skills": [],
            "projects": [
                {
                    "title": "Bird app",
                    "details": "",
                    "live_url": "https://invented.example.com",
                    "github_url": "https://github.com/me/bird",
                }
            ],
            "experience": [
                job | {"start_date": "2024-06", "end_date": "present"},
                job | {"start_date": "2019-01", "end_date": "present"},
            ],
        }
        with patch("services.ai._ask", return_value=json.dumps(answer)):
            items = ai.extract_resume("Tutor, June 2024 to now", ["Code -> https://github.com/me/bird"])
        self.assertEqual(items[0]["github_url"], "https://github.com/me/bird")
        self.assertNotIn("live_url", items[0])
        self.assertEqual((items[1]["start_date"], items[1]["end_date"]), ("2024-06", "present"))
        self.assertNotIn("start_date", items[2])
        self.assertNotIn("end_date", items[2])


class SavingTests(unittest.TestCase):
    def test_profile_still_opens_before_the_new_script_is_run(self):
        old = [{"id": "1", "category": "skills", "title": "SQL", "details": ""}]
        with (
            patch("services.database._signed_in_client", return_value=MagicMock()),
            patch("services.database._run", side_effect=[database.MissingTableError(), old]),
        ):
            self.assertEqual(database.list_items(), old)

    def test_new_columns_are_sent_only_when_used(self):
        client = MagicMock()
        plain = {"category": "skills", "title": "SQL", "details": ""}
        with (
            patch("services.database._signed_in_client", return_value=client),
            patch("services.database._run", return_value=[]),
        ):
            database.save_items([plain])
            self.assertEqual(client.table().insert.call_args.args[0], [plain])
            linked = plain | {"category": "projects", "live_url": "https://a.com"}
            database.save_items([plain, linked])
            sent = client.table().insert.call_args.args[0]
            self.assertEqual(sent, [plain | {"live_url": None}, linked])
            database.update_extras("1", {"live_url": "", "title": "no", "user_id": "no"})
            client.table().update.assert_called_once_with({"live_url": None})

    def test_import_form(self):
        items = [
            {"category": "projects", "title": "Bird app", "details": "", "github_url": "https://github.com/me/bird"},
            {"category": "experience", "title": "Tutor", "details": "", "start_date": "2024-06"},
        ]
        with patch("services.database.save_items", return_value=2) as save:
            app = open_page("views/import_resume.py", draft={"id": "d", "items": items})
            app.checkbox(key="keep-d-0").check()
            app.checkbox(key="keep-d-1").check()
            app.text_input(key="end_date-d-1").set_value("someday")
            click(app, "Save what I ticked")
            save.assert_not_called()
            app.text_input(key="end_date-d-1").set_value("Aug 2025")
            app.text_input(key="live_url-d-0").set_value("bird.example.com")
            click(app, "Save what I ticked")
        self.assertFalse(app.exception)
        project, job = save.call_args.args[0]
        self.assertEqual(project["live_url"], "https://bird.example.com")
        self.assertEqual(project["github_url"], "https://github.com/me/bird")
        self.assertEqual((job["start_date"], job["end_date"]), ("2024-06", "2025-08"))

    def test_edit_on_the_profile_page(self):
        item = {"id": "7", "category": "projects", "title": "Bird app", "details": ""}
        with (
            patch("services.database.list_items", return_value=[item]),
            patch("services.database.update_extras") as update,
        ):
            app = open_page("views/profile.py")
            app.text_input(key="live_url-7").set_value("bird.example.com")
            click(app, "Save")
        self.assertFalse(app.exception)
        update.assert_called_once_with(
            "7", {"live_url": "https://bird.example.com", "github_url": ""}
        )


def listed(number, **changes):
    item = {
        "name": f"Startup {number}",
        "url": f"https://www.ycombinator.com/companies/startup-{number}",
        "website": f"https://startup{number}.com",
        "one_liner": "Payroll for shops",
        "long_description": "",
        "status": "Active",
        "regions": ["India"],
        "tags": [],
        "team_size": 3,
        "batch": "Fall 2026",
        "isHiring": False,
    }
    return item | changes


LINES = ["Skills: Python", "Projects: Bird recognition app"]


class StartupTests(unittest.TestCase):
    def test_closed_and_odd_entries_are_dropped(self):
        self.assertIsNone(startups.from_directory(listed(1, status="Inactive")))
        self.assertIsNone(startups.from_directory(listed(1, one_liner=None)))
        self.assertIsNone(startups.from_directory(listed(1, url="https://evil.example.com")))
        self.assertEqual(startups.from_directory(listed(1, website="javascript:x"))["website"], "")

    def test_only_recent_batches_are_fetched(self):
        api = startups.BATCHES
        meta = {
            "batches": {
                "new": {"name": "Fall 2026", "api": f"{api}fall-2026.json"},
                "old": {"name": "Fall 2020", "api": f"{api}fall-2020.json"},
                "odd": {"name": "Fall 2026", "api": "http://127.0.0.1/"},
            }
        }
        startups.fetch_startups.clear()
        with patch("services.startups._get", side_effect=[meta, [listed(1)]]) as get:
            self.assertEqual(len(startups.fetch_startups(2025)), 1)
        self.assertEqual(get.call_args.args[0], f"{api}fall-2026.json")
        startups.fetch_startups.clear()

    def test_filters_and_order(self):
        items = [startups.from_directory(listed(n)) for n in range(5)]
        items.append(startups.from_directory(listed(9, one_liner="Bird recognition", isHiring=True)))
        self.assertEqual(startups.shortlist(items, LINES, "")[0]["name"], "Startup 9")
        self.assertTrue(startups.keep(items[0], "India", False))
        self.assertFalse(startups.keep(items[0], "Europe", False))
        self.assertFalse(startups.keep(items[0], "", True))

    def test_picks_must_be_real(self):
        items = [startups.from_directory(listed(n)) for n in range(2)]
        picks = [(1, 2), (1, 1), (9, 1), (2, 0), (0, 1)]
        answer = {"picks": [{"number": n, "fact_line": f, "why": "x"} for n, f in picks]}
        with patch("services.ai._ask", return_value=json.dumps(answer)):
            found = startups.find_startups(items, LINES, "")
        self.assertEqual([(s["name"], s["fact"]) for s in found], [("Startup 0", LINES[1])])

    def test_delete_my_data_forgets_the_results(self):
        with patch("services.database.delete_all_items", return_value=1):
            app = open_page("views/account.py", startups={"found": []})
            app.checkbox[0].check()
            click(app, "Delete my data")
        self.assertFalse(app.exception)
        self.assertNotIn("startups", app.session_state)

    def test_page_flow(self):
        items = [startups.from_directory(listed(n)) for n in range(3)]
        pick = [{"number": 1, "fact_line": 2, "why": "You built one."}]
        checked = [{"unsupported": ["Led a team"], "fact_lines": [1]}]
        with (
            patch("components.load_lines", return_value=LINES),
            patch("services.database.list_applications", return_value=[{"job_id": items[0]["id"]}]),
            patch("services.startups.fetch_startups", return_value=items),
            patch("services.startups.pick_startups", return_value=pick) as ask,
            patch("services.ai.draft_cold_email", return_value="Subject: Hi"),
            patch("services.drafts.check_claims", return_value=checked),
        ):
            app = open_page("views/startups.py")
            ask.assert_not_called()
            click(app, "Find startups")
            self.assertFalse(app.exception)
            click(app, "Find 5 more")
            self.assertEqual(ask.call_count, 2)
            names = [t.value for t in app.text if t.value.startswith("Startup")]
            self.assertEqual(names, ["Startup 1", "Startup 2"])  # 0 is already tracked
            app.button(key=f"write-{items[1]['id']}").click().run()
        self.assertFalse(app.exception)
        work = app.session_state["tailored"]
        self.assertEqual((work["job_id"], work["company"]), (items[1]["id"], "Startup 1"))
        self.assertTrue(work["pieces"][0]["problems"])  # Cannot be approved
        self.assertEqual(app.header[0].value, "Email to Startup 1")


if __name__ == "__main__":
    unittest.main()
