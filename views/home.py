import streamlit as st

from services.database import current_user
from settings import APP_NAME, TAGLINE

# Fixed words only. Nothing a person typed is ever put into this HTML.
st.html(
    f"""
<style>
.hero {{ background: linear-gradient(120deg, #0F1B2D 0%, #115E59 100%);
  border-radius: 18px; padding: 2.6rem 2.2rem; color: #F8FAFC; }}
.hero .name {{ color: #5EEAD4; font-weight: 600; margin: 0 0 .5rem; }}
.hero .line {{ font-size: clamp(1.7rem, 4.5vw, 2.5rem); font-weight: 700;
  line-height: 1.15; margin: 0 0 .9rem; text-wrap: balance; }}
.hero .more {{ font-size: 1.05rem; line-height: 1.55; margin: 0; color: #D5E3EA;
  max-width: 34rem; }}
</style>
<div class="hero">
  <p class="name">{APP_NAME}</p>
  <p class="line">{TAGLINE}</p>
  <p class="more">See how your resume compares with a real job, learn what is missing,
  and write to companies using only facts you can back up.</p>
</div>"""
)
st.title("Where do you want to start?")

SIGNED_IN = [
    ("Build your profile", "Read your resume and add project links and dates.",
     "views/import_resume.py", "Build my profile", "person_add"),
    ("Match a job", "See which requirements your resume already shows.",
     "views/job_match.py", "Compare with a job", "target"),
    ("Find jobs", "Search popular sites and company boards, ranked by your skills.",
     "views/find_jobs.py", "Search jobs", "search"),
    ("Find startups", "Meet new startups that fit you, and write to them.",
     "views/startups.py", "Find startups", "rocket_launch"),
    ("Write an application", "Draft bullets and an email with every claim checked.",
     "views/drafts.py", "Open drafts", "edit_note"),
    ("Stay on track", "Keep every application, next step and deadline together.",
     "views/tracker.py", "Open tracker", "view_kanban"),
]
VISITOR = [
    ("Try a sample", "See a finished match. No account needed.",
     "views/demo.py", "Open the sample", "science"),
    ("Use your own resume", "Create a free account to save your profile and matches.",
     "views/account.py", "Sign in or create an account", "key"),
    ("Browse jobs", "Look through public company job boards.",
     "views/find_jobs.py", "Browse company boards", "search"),
]

cards = SIGNED_IN if current_user() else VISITOR
for start in range(0, len(cards), 2):
    for column, card in zip(st.columns(2), cards[start : start + 2], strict=False):
        name, words, page, label, icon = card
        with column.container(border=True, height="stretch"):
            st.subheader(name)
            st.write(words)
            st.page_link(page, label=label, icon=f":material/{icon}:")

st.page_link(
    "views/privacy.py", label="How your information is handled", icon=":material/lock:"
)
