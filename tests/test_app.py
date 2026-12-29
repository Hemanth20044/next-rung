"""Run with: python -m unittest discover tests   (no keys or internet needed)"""

import base64
import json
import sys
import unittest
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from unittest.mock import patch

import httpx
import pymupdf
from streamlit.testing.v1 import AppTest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import components  # noqa: E402, F401  (loaded early so tests can patch it)
from services import ai, database, drafts, job_checks, jobs, links, match, tracker  # noqa: E402
from services.pdf import PDFError, read_pdf  # noqa: E402


def make_pdf(text: str = "", **save_options) -> bytes:
    with pymupdf.open() as document:
        page = document.new_page()
        if text:
            page.insert_text((72, 72), text)
        return document.tobytes(**save_options)


class PDFTests(unittest.TestCase):
    def test_reads_text(self):
        self.assertIn("Hello resume", read_pdf(make_pdf("Hello resume")))

    def test_bad_files_are_explained(self):
        locked = make_pdf(
            "x", encryption=pymupdf.PDF_ENCRYPT_AES_256, user_pw="a", owner_pw="b"
        )
        for data in (b"", b"not a pdf", make_pdf(), locked):
            with self.subTest(data=data[:10]), self.assertRaises(PDFError):
                read_pdf(data)

    def test_very_long_files_are_refused(self):
        with pymupdf.open() as document:
            for _ in range(21):
                document.new_page().insert_text((72, 72), "Page")
            data = document.tobytes()
        with self.assertRaisesRegex(PDFError, "20 pages"):
            read_pdf(data)


class PageTests(unittest.TestCase):
    def test_pages_open(self):
        for view in (None, "views/account.py", "views/demo.py", "views/privacy.py", "views/find_jobs.py", "views/job_match.py", "views/resume.py"):
            with self.subTest(view=view):
                app = AppTest.from_file(str(ROOT / "menu.py"), default_timeout=30).run()
                if view:
                    app.switch_page(view).run()
                self.assertFalse(app.exception)
                self.assertTrue(app.title)

    def test_missing_keys_are_explained(self):
        with (
            patch("services.ai.get_secret", return_value=""),
            patch("services.database.get_secret", return_value=""),
        ):
            with self.assertRaisesRegex(ai.AIError, "GEMINI_API_KEY"):
                ai.review_resume("text", "job")
            with self.assertRaisesRegex(database.DatabaseError, "SUPABASE_URL"):
                database.sign_in("a@example.com", "password")


ADVERT = "We need someone who knows Python and can drive. " * 3

ITEMS = [
    {"category": "education", "title": "BSc Maths", "details": "2024"},
    {"category": "projects", "title": "Bird app", "details": "Built it"},
    {"category": "skills", "title": "Python", "details": ""},
    {"category": "skills", "title": "Excel", "details": ""},
]


class ProfileTests(unittest.TestCase):
    def open_page(self, view, **state):
        app = AppTest.from_file(str(ROOT / "menu.py"), default_timeout=30)
        app.session_state["user"] = {"id": "user-1", "email": "a@example.com"}
        for name, value in state.items():
            app.session_state[name] = value
        app.run()
        app.switch_page(view).run()
        self.assertFalse(app.exception)
        return app

    def click(self, app, label):
        next(b for b in app.button if b.label == label).click().run()
        self.assertFalse(app.exception)

    def test_private_pages_need_sign_in(self):
        app = AppTest.from_file(str(ROOT / "menu.py"), default_timeout=30).run()
        for view in ("views/profile.py", "views/import_resume.py"):
            with self.subTest(view=view), self.assertRaises(ValueError):
                app.switch_page(view)

    def test_upload_warns_and_saves_nothing(self):
        with (
            patch("services.ai.extract_resume", return_value=ITEMS),
            patch("services.database.save_items") as save,
        ):
            app = self.open_page("views/import_resume.py")
            self.assertTrue(any("Google may use" in c.value for c in app.caption))
            app.file_uploader[0].upload("cv.pdf", make_pdf("My resume")).run()
            self.click(app, "Send to Gemini and read")
        self.assertEqual(app.session_state["draft"]["items"], ITEMS)
        self.assertFalse(any(box.value for box in app.checkbox))
        save.assert_not_called()

    def test_only_approved_items_are_saved(self):
        with patch("services.database.save_items", return_value=2) as save:
            app = self.open_page(
                "views/import_resume.py", draft={"id": "d", "items": ITEMS}
            )
            self.click(app, "Save what I ticked")
            save.assert_not_called()

            app.checkbox(key="keep-d-1").check()
            app.text_input(key="title-d-1").set_value("Bird finder")
            app.pills[0].set_value(["Excel"])
            self.click(app, "Save what I ticked")
        saved = sorted(save.call_args.args[0], key=lambda item: item["title"])
        self.assertEqual(
            saved,
            [
                {"category": "projects", "title": "Bird finder", "details": "Built it"},
                {"category": "skills", "title": "Excel", "details": ""},
            ],
        )
        self.assertNotIn("draft", app.session_state)

    def test_delete_needs_confirmation(self):
        with patch("services.database.delete_all_items", return_value=3) as delete:
            app = self.open_page("views/account.py")
            self.click(app, "Delete my data")
            delete.assert_not_called()
            app.checkbox[0].check()
            self.click(app, "Delete my data")
            delete.assert_called_once()

    def test_sign_out_forgets_everything(self):
        app = self.open_page("views/account.py", draft={"id": "d", "items": ITEMS})
        self.click(app, "Sign out")
        self.assertNotIn("user", app.session_state)
        self.assertNotIn("draft", app.session_state)


class ServiceTests(unittest.TestCase):
    def test_admin_keys_are_refused(self):
        def old_key(role):
            body = base64.urlsafe_b64encode(json.dumps({"role": role}).encode())
            return f"eyJ.{body.decode().rstrip('=')}.x"

        self.assertTrue(database._is_admin_key("sb_secret_abc"))
        self.assertTrue(database._is_admin_key(old_key("service_role")))
        self.assertFalse(database._is_admin_key(old_key("anon")))
        self.assertFalse(database._is_admin_key("sb_publishable_abc"))

    def test_extraction_is_cleaned(self):
        answer = {
            "education": [{"title": " BSc ", "details": "x" * 3000}],
            "skills": ["Python", "Python ", ""],
            "projects": [],
            "experience": [],
        }
        with patch("services.ai._ask", return_value=json.dumps(answer)):
            items = ai.extract_resume("text")
        self.assertEqual([item["title"] for item in items], ["BSc", "Python"])
        self.assertEqual(len(items[0]["details"]), 2000)
        with patch("services.ai._ask", return_value="oops"):
            with self.assertRaises(ai.AIError):
                ai.extract_resume("text")


def need(group, status="matched", line=1, must=False, text="Something"):
    return {
        "text": text,
        "group": group,
        "status": status,
        "resume_line": line,
        "must_have": must,
    }


class MatchTests(unittest.TestCase):
    def test_weights(self):
        self.assertEqual(
            match.WEIGHTS,
            {
                "required_skills": 50,
                "experience_projects": 30,
                "preferred": 10,
                "education": 10,
            },
        )
        for group, weight in match.WEIGHTS.items():
            with self.subTest(group=group):
                needs = [need(g, "matched" if g == group else "missing") for g in match.WEIGHTS]
                self.assertEqual(match.score_match(needs)["total"], weight)

    def test_partial_and_averages(self):
        needs = [
            need("required_skills"),
            need("required_skills", "missing"),
            need("experience_projects", "partial"),
            need("preferred", "missing"),
            need("education"),
        ]
        self.assertEqual(match.score_match(needs)["total"], 25 + 15 + 0 + 10)

    def test_unused_groups_share_their_points(self):
        needs = [need("required_skills"), need("experience_projects", "missing")]
        result = match.score_match(needs)
        self.assertEqual(result["total"], 63)  # 50 of 80, scaled to 100
        self.assertEqual(set(result["groups"]), {"required_skills", "experience_projects"})
        with self.assertRaises(ValueError):
            match.score_match([])

    def test_credit_needs_a_real_line(self):
        lines = ["first", "second"]
        needs = [need("education", line=n) for n in (2, 0, 3, -1)]
        needs.append(need("education", "missing", line=1))
        checked = match.attach_evidence(needs, lines)
        self.assertEqual([c["evidence"] for c in checked], ["second", "", "", "", ""])
        self.assertEqual([c["status"] for c in checked], ["matched"] + ["missing"] * 4)

    def test_preferred_is_never_a_must_have(self):
        checked = match.attach_evidence([need("preferred", must=True)], ["x"])
        self.assertFalse(checked[0]["must_have"])

    def test_bad_adverts_use_no_ai(self):
        for advert, words in (("", "first"), ("Too short", "too short")):
            with (
                self.subTest(advert=advert),
                patch("services.ai.compare_job") as compare,
            ):
                app = ProfileTests.open_page(self, "views/job_match.py")
                app.text_area[0].set_value(advert)
                ProfileTests.click(self, app, "Compare")
                self.assertIn(words, app.error[0].value)
                compare.assert_not_called()

    def test_page_shows_match_and_failed_must_haves(self):
        needs = [
            need("required_skills", text="Python"),
            need("required_skills", "missing", 0, must=True, text="Driving licence"),
        ]
        with (
            patch("services.ai.compare_job", return_value=needs),
            patch("components.list_proof", return_value=[]),
        ):
            app = ProfileTests.open_page(self, "views/job_match.py")
            app.segmented_control[0].set_value("pdf").run()
            app.file_uploader[0].upload("cv.pdf", make_pdf("Uses Python daily"))
            app.text_area[0].set_value(ADVERT)
            ProfileTests.click(self, app, "Compare")
        self.assertFalse(app.exception)
        self.assertEqual(app.metric[0].label, "Resume match")
        self.assertEqual(app.metric[0].value, "50 / 100")
        self.assertIn("does not show", app.error[0].value)
        shown = [element.value for element in app.text]
        self.assertIn("• Driving licence", shown)
        self.assertIn("Uses Python daily", shown)


def checked_need(status, text="Python", must=False):
    evidence = "" if status == "missing" else "a line"
    return {
        "text": text,
        "group": "required_skills",
        "status": status,
        "must_have": must,
        "evidence": evidence,
    }


def saved_run(number, status, source="profile"):
    return {
        "id": f"run-{number}",
        "job_id": "job",
        "job_title": "Analyst",
        "source": source,
        "requirements": [checked_need(status), checked_need("matched", "Excel")],
        "created_at": f"2026-12-0{number}T10:00:00+00:00",
    }


class ProofTests(unittest.TestCase):
    open_page = ProfileTests.open_page
    click = ProfileTests.click

    def add(self, link_error=None):
        with (
            patch("services.database.list_proof", return_value=[]),
            patch("services.database.add_proof") as add,
            patch("services.links.check_link", side_effect=link_error),
        ):
            app = self.open_page("views/proof.py")
            app.text_input[0].set_value("Bird app")
            app.text_input[1].set_value("https://example.com")
            self.click(app, "Add")
        return add.call_args.args

    def test_label_follows_the_link_check(self):
        good = ("project", "Bird app", "", "https://example.com", True)
        self.assertEqual(self.add(), good)
        self.assertEqual(self.add(links.LinkError("No."))[-1], False)

    def test_only_two_labels(self):
        item = {"kind": "project", "title": "A", "details": "b\nc", "link_worked_at": None}
        self.assertEqual(match.proof_lines([item]), ["Added project (My claim): A. b c"])
        item["link_worked_at"] = "2026-12-01"
        self.assertEqual(match.proof_label(item), "Link works")
        for path in [ROOT / "components.py", *ROOT.glob("views/*.py")]:
            self.assertNotIn("verified", path.read_text(encoding="utf-8").lower())

    def test_private_addresses_are_refused(self):
        for url in (
            "http://127.0.0.1",
            "http://localhost",
            "http://10.0.0.1",
            "http://169.254.169.254/latest",
            "http://[::1]/",
            "http://[::ffff:127.0.0.1]/",
            "http://2130706433/",
            "https://user:pw@example.com",
            "https://example.com:8080",
            "file:///C:/secret.txt",
            "nonsense",
        ):
            with self.subTest(url=url), self.assertRaises(links.LinkError):
                links.check_link(url)

    def test_redirects_are_checked_too(self):
        real_open = links._open

        def fake(url):
            if url.host == "example.com":
                return 302, "http://127.0.0.1/"
            return real_open(url)

        with patch("services.links._open", side_effect=fake):
            with self.assertRaisesRegex(links.LinkError, "public"):
                links.check_link("https://example.com")
        with patch("services.links._open", return_value=(302, "/again")):
            with self.assertRaisesRegex(links.LinkError, "too many"):
                links.check_link("https://example.com")
        with patch("services.links._open", return_value=(404, "")):
            with self.assertRaises(links.LinkError):
                links.check_link("https://example.com")


class ProgressTests(unittest.TestCase):
    open_page = ProfileTests.open_page
    click = ProfileTests.click

    def test_scores_are_compared(self):
        runs = [saved_run(1, "missing"), saved_run(2, "matched", "pdf")]
        with patch("services.database.list_matches", return_value=runs):
            app = self.open_page("views/progress.py")
        shown = [(m.label, m.value, m.delta) for m in app.metric]
        self.assertEqual(shown[0][:2], ("Before", "50 / 100"))
        self.assertEqual(shown[1], ("Now", "100 / 100", "50 points"))
        self.assertIn("Python", [t.value for t in app.text])
        self.assertTrue(any("other used a PDF" in w.value for w in app.warning))

    def test_match_again_keeps_the_requirements(self):
        answer = {
            "checks": [
                {"number": 2, "status": "matched", "resume_line": 2},
                {"number": 1, "status": "matched", "resume_line": 1},
            ]
        }
        proof = [{"kind": "project", "title": "Python bot", "details": "", "link_worked_at": None}]
        with (
            patch("services.database.list_matches", return_value=[saved_run(1, "missing")]),
            patch("components.list_proof", return_value=proof),
            patch("components.list_items", return_value=ITEMS[3:]),
            patch("services.ai._ask", return_value=json.dumps(answer)),
            patch("services.database.save_match") as save,
        ):
            app = self.open_page("views/progress.py")
            self.click(app, "Match again and save")
        job_id, _, source, needs = save.call_args.args
        self.assertEqual((job_id, source), ("job", "profile"))
        self.assertEqual([n["text"] for n in needs], ["Python", "Excel"])
        self.assertEqual(needs[0]["evidence"], "Added project (My claim): Python bot.")
        self.assertEqual(needs[1]["evidence"], "Skills: Excel")

    def test_skipped_requirements_are_not_guessed(self):
        with patch("services.ai._ask", return_value='{"checks": []}'):
            with self.assertRaises(ai.AIError):
                ai.recheck_requirements(["x"], [checked_need("missing")])

    def test_save_and_plan_after_a_match(self):
        needs = [need("required_skills", "missing", 0, text="Python")]
        plan = {
            "plans": [
                {
                    "number": 1,
                    "steps": ["Learn basics"],
                    "search_for": "python basics",
                    "project_title": "Tip calculator",
                    "project_steps": "Make it.",
                }
            ]
        }
        with (
            patch("components.list_items", return_value=ITEMS),
            patch("components.list_proof", return_value=[]),
            patch("services.ai.compare_job", return_value=needs),
            patch("services.ai._ask", return_value=json.dumps(plan)),
            patch("services.database.save_match") as save,
        ):
            app = self.open_page("views/job_match.py")
            app.text_area[0].set_value(ADVERT)
            self.click(app, "Compare")
            save.assert_not_called()
            self.click(app, "Make my learning plan")
            self.assertIn("Tip calculator", [t.value for t in app.text])
            app.text_input[0].set_value("Analyst")
            self.click(app, "Save this match")
            save.assert_called_once()
        self.assertTrue(app.session_state["match"]["saved"])

    def test_delete_covers_every_table(self):
        tables = []

        class Query:
            def delete(self):
                return self

            def eq(self, *_):
                return self

        class Client:
            def table(self, name):
                tables.append(name)
                return Query()

        outcomes = [[{}], database.MissingTableError(), [{}, {}], [{}], []]
        with (
            patch("services.database._signed_in_client", return_value=Client()),
            patch("services.database.current_user", return_value={"id": "u"}),
            patch("services.database._run", side_effect=outcomes),
        ):
            self.assertEqual(database.delete_all_items(), 4)
        self.assertEqual(
            tables, ["profile_items", "proof_items", "job_matches", "applications", "job_checks"]
        )


def result(*unsupported, lines=(1,)):
    return {"unsupported": list(unsupported), "fact_lines": list(lines)}


FACTS = ["Skills: Python", "Experience: Tutor 2023"]


class DraftTests(unittest.TestCase):
    open_page = ProfileTests.open_page
    click = ProfileTests.click

    def check(self, kind, text, answer, job="Analyst"):
        piece = drafts.new_piece(kind, text)
        with patch("services.drafts.check_claims", return_value=[answer]):
            drafts.check_pieces([piece], FACTS, job)
        return piece

    def test_unsupported_text_cannot_be_approved(self):
        bad = [
            self.check("bullet", "Led a team", result("Led a team")),
            self.check("bullet", "Taught 40 pupils", result()),
            self.check("bullet", "Used Python", result(lines=(0, 9))),
            drafts.new_piece("bullet", "Never checked"),
        ]
        for piece in bad:
            with self.subTest(text=piece["text"]):
                drafts.approve(piece, True)
                self.assertFalse(piece["approved"])
        self.assertEqual(drafts.approved_text(bad), "")

        good = self.check("bullet", "Tutored in 2023", result(lines=(2,)))
        drafts.approve(good, True)
        self.assertEqual(good["support"], [FACTS[1]])
        self.assertIn("Tutored in 2023", drafts.approved_text([*bad, good]))

    def test_job_numbers_are_fine_in_the_email_only(self):
        job = "Analyst 2"
        self.assertFalse(self.check("email", "For Analyst 2", result(), job)["problems"])
        self.assertTrue(self.check("bullet", "For Analyst 2", result(), job)["problems"])

    def test_edits_cancel_approval(self):
        piece = self.check("bullet", "Used Python", result())
        drafts.approve(piece, True)
        self.assertTrue(drafts.apply_edits([piece], ["Used Python"])[0]["approved"])
        edited = drafts.apply_edits([piece], ["Mastered Python"])[0]
        self.assertFalse(edited["approved"])
        self.assertEqual(edited["problems"], [drafts.NOT_CHECKED])
        self.assertEqual(drafts.apply_edits([piece], [" "]), [])

    def test_page_flow(self):
        written = {"bullets": ["Used Python", "Led a team"], "email": "Dear hiring team,"}
        first = [result(), result("Led a team"), result(lines=())]
        with (
            patch("services.database.list_matches", return_value=[saved_run(1, "missing")]),
            patch("components.load_lines", return_value=FACTS),
            patch("services.ai.draft_application", return_value=written),
            patch("services.drafts.check_claims", side_effect=[first, [result("Expert")]]),
            patch("services.database.save_approved_text") as save,
        ):
            app = self.open_page("views/drafts.py")
            self.click(app, "Write drafts")
            self.assertEqual([box.disabled for box in app.checkbox], [False, True, False])
            self.assertEqual(len(app.code), 0)

            app.checkbox[0].check()
            app.checkbox[2].check()
            self.click(app, "Save edits and approvals")
            self.assertIn("Used Python", app.code[0].value)
            self.assertNotIn("Led a team", app.code[0].value)
            self.click(app, "Save approved text to tracker")
            self.assertNotIn("Led a team", save.call_args.args[-1])

            app.text_area[0].set_value("Expert in Python")
            self.click(app, "Save edits and approvals")
            self.assertTrue(app.checkbox[0].disabled)
            self.assertNotIn("Python", app.code[0].value)


def application(number, status="saved", days=None):
    deadline = (date.today() + timedelta(days)).isoformat() if days is not None else None
    return {
        "id": f"app-{number}",
        "job_id": None,
        "title": f"Job {number}",
        "company": "",
        "status": status,
        "next_step": "",
        "deadline": deadline,
        "notes": "",
        "approved_text": "",
    }


class TrackerTests(unittest.TestCase):
    open_page = ProfileTests.open_page
    click = ProfileTests.click

    def test_deadlines(self):
        today = date.today()
        cases = {-2: "🔴 Overdue by 2 days", -1: "🔴 Overdue by 1 day", 0: "🟠 Due today"}
        cases |= {1: "🟠 Due in 1 day", 3: "🟠 Due in 3 days", 4: "Due in 4 days"}
        for days, label in cases.items():
            with self.subTest(days=days):
                left = tracker.days_left(application(1, days=days), today)
                self.assertEqual(tracker.deadline_label(left), label)
        self.assertIsNone(tracker.days_left(application(1, "rejected", -5), today))

    def test_overdue_is_highlighted_and_first(self):
        items = [
            application(1),
            application(2, "withdrawn", -9),
            application(3, days=5),
            application(4, "applied", -2),
        ]
        with patch("services.database.list_applications", return_value=items):
            app = self.open_page("views/tracker.py")
        self.assertEqual(app.error[0].title if hasattr(app.error[0], "title") else "", "Overdue: 1")
        titles = [t.value for t in app.text if t.value.startswith("Job")]
        self.assertEqual(titles, ["Job 4", "Job 3", "Job 1", "Job 2"])
        self.assertTrue(any("red[**🔴 Overdue by 2 days" in m.value for m in app.markdown))

    def test_add_and_step_done(self):
        with (
            patch("services.database.list_applications", return_value=[application(1, days=1)]),
            patch("services.database.add_application") as add,
            patch("services.database.update_application") as update,
        ):
            app = self.open_page("views/tracker.py")
            self.click(app, "Step done")
            update.assert_called_with("app-1", {"next_step": "", "deadline": None})
            app.text_input(key="title-new-0").set_value("Baker")
            app.date_input(key="deadline-new-0").set_value(date(2027, 1, 5))
            self.click(app, "Add")
        saved = add.call_args.args[0]
        self.assertEqual((saved["title"], saved["deadline"]), ("Baker", "2027-01-05"))


NOW = datetime.now(UTC)
SEARCH = {
    "keywords": "",
    "where": "",
    "internship": False,
    "remote": False,
    "days": None,
    "country": None,
    "greenhouse": ["acme"],
    "lever": [],
    "pages": 1,
}


def job(number, text="", days=1, **changes):
    base = {
        "key": f"greenhouse:acme:{number}",
        "source": "Greenhouse",
        "title": f"Role {number}",
        "company": "Acme",
        "location": "Paris",
        "site": "Greenhouse",
        "links": [("Greenhouse", "https://example.com/job")],
        "date": (NOW - timedelta(days=days)).isoformat(),
        "date_kind": "Posted",
        "text": text or "Some advert",
        "internship": False,
        "remote": False,
    }
    return base | changes


class JobTests(unittest.TestCase):
    open_page = ProfileTests.open_page
    click = ProfileTests.click

    def test_sources_give_the_same_fields(self):
        popular = jobs.from_jsearch(
            {
                "job_id": "abc==",
                "job_title": "Data Analyst",
                "employer_name": "Acme",
                "job_publisher": "LinkedIn",
                "job_apply_link": "https://linkedin.com/1",
                "apply_options": [
                    {"publisher": "LinkedIn", "apply_link": "https://linkedin.com/1"},
                    {"publisher": "Indeed", "apply_link": "https://indeed.com/1"},
                    {"publisher": "Odd", "apply_link": "javascript:alert(1)"},
                ],
                "job_employment_type": "Internship",
                "job_city": "Leeds",
                "job_country": "GB",
                "job_is_remote": False,
                "job_posted_at_datetime_utc": "2026-12-01T10:00:00.000Z",
            }
        )
        greenhouse = jobs.from_greenhouse(
            {
                "id": 2,
                "title": "International Sales",
                "location": {"name": "Remote, Spain"},
                "first_published": "2026-12-01T23:00:00-05:00",
                "content": "&lt;p&gt;Know R&amp;amp;D&lt;/p&gt;&lt;li&gt;SQL&lt;/li&gt;",
            },
            "acme",
        )
        lever = jobs.from_lever(
            {
                "id": "3",
                "text": "Engineer",
                "createdAt": 1788199939703,
                "workplaceType": "remote",
                "categories": {"commitment": "Internship", "location": "Oslo"},
                "lists": [{"text": "Needs", "content": "<li>Python</li>"}],
            },
            "acme",
        )
        self.assertEqual([site for site, _ in popular["links"]], ["LinkedIn", "Indeed"])
        self.assertEqual((popular["internship"], popular["remote"]), (True, False))
        self.assertEqual((popular["location"], popular["date"][:10]), ("Leeds, GB", "2026-12-01"))
        self.assertEqual(set(popular), set(lever))
        self.assertEqual((greenhouse["internship"], greenhouse["remote"]), (False, True))
        self.assertEqual(greenhouse["date"][:10], "2026-12-02")
        self.assertEqual(greenhouse["text"], "Know R&D\nSQL")
        self.assertEqual((lever["internship"], lever["remote"]), (True, True))
        self.assertIn("Python", lever["text"])
        self.assertEqual(set(greenhouse), set(lever))

    def test_filters(self):
        def kept(item, **changes):
            return jobs.keep(item, SEARCH | changes, NOW)

        self.assertTrue(kept(job(1)))
        self.assertFalse(kept(job(1), internship=True))
        self.assertTrue(kept(job(1, internship=True), internship=True))
        self.assertFalse(kept(job(1), remote=True))
        self.assertTrue(kept(job(1, days=6), days=7))
        self.assertFalse(kept(job(1, days=8), days=7))
        midnight = (NOW - timedelta(days=7)).replace(hour=0, minute=0, second=0)
        self.assertTrue(kept(job(1, date=midnight.isoformat()), days=7))
        self.assertFalse(kept(job(1, date=None), days=7))
        self.assertTrue(kept(job(1, "Uses SQL daily"), keywords="sql role"))
        self.assertFalse(kept(job(1), keywords="sql"))
        self.assertFalse(kept(job(1), where="rome"))

    def test_names_skills_and_repeats(self):
        typed = "https://jobs.lever.co/Acme/123, figma ../secret a/b"
        self.assertEqual(jobs.board_names(typed), ["acme", "figma"])
        advert = job(1, "Our R&D team uses C++ and SQL. Let's go!")
        skills = ["R", "Go", "C", "C++", "Basic SQL", "Java"]
        self.assertEqual(jobs.skills_mentioned(skills, advert), ["C++", "Basic SQL"])
        copy = job(1, source="JSearch")
        self.assertEqual(jobs.without_repeats([copy, job(1)]), [job(1)])
        again = copy | {"key": "jsearch:other"}
        elsewhere = again | {"location": "Rome", "key": "jsearch:third"}
        self.assertEqual(jobs.without_repeats([copy, again, elsewhere]), [copy, elsewhere])

    def test_jsearch_request_and_cache(self):
        item = {"job_id": "1", "job_title": "Analyst", "job_apply_link": "https://x.com"}
        reply = httpx.Response(
            200, json={"data": {"jobs": [item], "cursor": "next"}}, headers={"X-RateLimit-Requests-Remaining": "150"}
        )
        jobs.fetch_jsearch.clear()
        with (
            patch("services.jobs.get_secret", return_value="hidden-key"),
            patch("services.jobs.httpx.get", return_value=reply) as get,
        ):
            for _ in range(2):
                answer = jobs.fetch_jsearch("data", "gb", 7, True, True, "here", "me")
            get.assert_called_once()
            self.assertEqual((answer["left"], len(answer["jobs"])), ("150", 1))
            sent = get.call_args.kwargs["params"]
            self.assertTrue(get.call_args.args[0].endswith("/search-v2"))
            self.assertEqual((sent["cursor"], answer["cursor"]), ("here", "next"))
            self.assertEqual((sent["date_posted"], sent["employment_types"]), ("week", "INTERN"))
            self.assertNotIn("hidden-key", str(sent) + get.call_args.args[0])
            for code in (403, 429, 500):
                get.return_value = httpx.Response(code)
                with self.subTest(code=code), self.assertRaises(jobs.JobsError):
                    jobs.fetch_jsearch(f"error {code}", "gb", None, False, False, "", "me")
        self.assertEqual(
            jobs.jsearch_query(" Data  Analyst", "Leeds", True, False),
            "data analyst internship in leeds",
        )

    def test_popular_sites_pages_and_sign_in(self):
        search = SEARCH | {"greenhouse": [], "country": "gb", "keywords": "data", "pages": 1}

        def fetch(query, country, days, internship, remote, cursor, person):
            page = 2 if cursor == "next" else 1
            listed = [job(page, key=f"jsearch:{page}", source="JSearch")]
            return {"jobs": listed, "left": "9", "cursor": "next"}

        with (
            patch("services.jobs.fetch_jsearch", side_effect=fetch) as get,
            patch("services.jobs.jsearch_ready", return_value=True),
            patch("services.database.list_items", return_value=[]),
            patch("services.database.list_job_checks", return_value=[]),
            patch("components.load_lines", return_value=[]),
        ):
            app = self.open_page("views/find_jobs.py", job_search=search)
            self.assertEqual(get.call_count, 1)
            self.click(app, "Get about 10 more from popular sites")
            titles = [t.value for t in app.text if t.value.startswith("Role")]
            self.assertEqual(titles, ["Role 1", "Role 2"])

            get.reset_mock()
            app = AppTest.from_file(str(ROOT / "menu.py"), default_timeout=30)
            app.session_state["job_search"] = search | {"pages": 1}
            app.run()
            app.switch_page("views/find_jobs.py").run()
            self.assertFalse(app.exception)
            get.assert_not_called()

    def test_daily_limit(self):
        def checks(count, when=NOW):
            return [{"created_at": when.isoformat()}] * count

        self.assertEqual(job_checks.allowed_now([]), 5)
        self.assertEqual(job_checks.allowed_now(checks(18)), 2)
        self.assertEqual(job_checks.allowed_now(checks(25)), 0)
        self.assertEqual(job_checks.allowed_now(checks(25, NOW - timedelta(days=1))), 5)

    def test_page_ranks_and_limits_ai(self):
        listed = [
            job(1, "Nothing"),
            job(2, "Python"),
            job(3, "Python and Excel"),
            job(4, "Checked before"),
        ]
        lines = ["Skills: Python"]
        saved = {
            "job_key": listed[3]["key"],
            "fingerprint": job_checks.fingerprint(listed[3], lines),
            "requirements": [checked_need("matched"), checked_need("missing", must=True)],
            "created_at": NOW.isoformat(),
        }
        with (
            patch("services.jobs.fetch_greenhouse", return_value=listed),
            patch("services.database.list_items", return_value=ITEMS),
            patch("services.database.list_job_checks", return_value=[saved]),
            patch("components.load_lines", return_value=lines),
            patch("services.job_checks.compare_job", return_value=[need("education")]) as ask,
            patch("services.job_checks.save_job_check") as save,
        ):
            app = self.open_page("views/find_jobs.py", job_search=SEARCH)
            ask.assert_not_called()
            titles = [t.value for t in app.text if t.value.startswith("Role")]
            self.assertEqual(titles, ["Role 4", "Role 3", "Role 2", "Role 1"])
            self.assertTrue(any("50 / 100" in m.value for m in app.markdown))
            self.click(app, "Check the top 3 jobs with AI")
        self.assertEqual(ask.call_count, 3)  # Not the one already saved
        self.assertEqual(save.call_args_list[0].args[0], "greenhouse:acme:3")

    def test_page_is_open_without_sign_in(self):
        with patch("services.jobs.fetch_greenhouse", return_value=[job(1)]):
            app = AppTest.from_file(str(ROOT / "menu.py"), default_timeout=30)
            app.session_state["job_search"] = SEARCH
            app.run()
            app.switch_page("views/find_jobs.py").run()
        self.assertFalse(app.exception)
        self.assertIn("Role 1", [t.value for t in app.text])


if __name__ == "__main__":
    unittest.main()
