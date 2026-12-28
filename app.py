"""Start here. Run with: python -m streamlit run app.py"""

import streamlit as st

from services.database import DatabaseError, current_user
from services.password_reset import open_link
from settings import APP_NAME, SOURCE_URL

st.set_page_config(page_title=APP_NAME, page_icon="🪜")

# Someone arriving from a password reset email. The link is removed from the
# address bar straight away, and works only once.
reset, code = st.query_params.get("reset"), st.query_params.get("code")
if reset or code:
    st.query_params.clear()
if reset:
    try:
        open_link(reset, code or "")
    except DatabaseError as error:
        st.session_state.reset_error = str(error)
if problem := st.session_state.pop("reset_error", None):
    st.error(problem)

if "recovery" in st.session_state:
    st.navigation([st.Page("views/new_password.py", title="New password")]).run()
    st.stop()

signed_in = current_user() is not None

start = [
    st.Page("views/home.py", title="Home", icon="🏠", default=True),
    st.Page("views/demo.py", title="Try a sample", icon="🧪"),
    st.Page("views/account.py", title="Account", icon="🔑"),
]
about_me = [
    st.Page("views/import_resume.py", title="Build my profile", icon="📥"),
    st.Page("views/profile.py", title="My profile", icon="👤"),
    st.Page("views/proof.py", title="My proof", icon="📎"),
]
jobs = [
    st.Page("views/find_jobs.py", title="Find jobs", icon="🔎"),
    st.Page("views/job_match.py", title="Resume match", icon="🎯"),
    st.Page("views/resume.py", title="Resume notes", icon="📄"),
]
if signed_in:
    jobs += [
        st.Page("views/progress.py", title="My progress", icon="📈"),
        st.Page("views/drafts.py", title="Tailored drafts", icon="✍️"),
        st.Page("views/tracker.py", title="Application tracker", icon="🗂️"),
    ]
help_pages = [
    st.Page("views/privacy.py", title="Privacy", icon="🔒"),
    st.Page("views/setup_check.py", title="Setup check", icon="🔧"),
]

menu = {"": start}
if signed_in:
    menu["About me"] = about_me
menu["Jobs"] = jobs
menu["Help"] = help_pages

page = st.navigation(menu)
if SOURCE_URL:
    st.sidebar.link_button("Source code", SOURCE_URL)
page.run()
