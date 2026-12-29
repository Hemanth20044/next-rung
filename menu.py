"""The menu and pages. Start the app with app.py, which runs this file."""

import streamlit as st

from components import require_sign_in
from services import stay
from services.database import DatabaseError, current_user, restore_login
from services.password_reset import open_link
from settings import APP_NAME, SOURCE_URL

st.set_page_config(page_title=APP_NAME, page_icon="static/icon.svg")
st.logo("static/logo.svg", size="large", icon_image="static/icon.svg")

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

restore_login()
stay.sync()
signed_in = current_user() is not None

start = [
    st.Page("views/home.py", title="Home", icon=":material/home:", default=True),
    st.Page("views/demo.py", title="Try a sample", icon=":material/science:"),
    st.Page("views/account.py", title="Account", icon=":material/key:"),
]
about_me = [
    st.Page("views/import_resume.py", title="Build my profile", icon=":material/person_add:"),
    st.Page("views/profile.py", title="My profile", icon=":material/person:"),
    st.Page("views/proof.py", title="My proof", icon=":material/attach_file:"),
]
jobs = [
    st.Page("views/find_jobs.py", title="Find jobs", icon=":material/search:"),
    st.Page("views/job_match.py", title="Resume match", icon=":material/target:"),
    st.Page("views/resume.py", title="Resume notes", icon=":material/description:"),
]
my_jobs = [
    st.Page("views/progress.py", title="My progress", icon=":material/trending_up:"),
    st.Page("views/startups.py", title="Find startups", icon=":material/rocket_launch:"),
    st.Page("views/drafts.py", title="Tailored drafts", icon=":material/edit_note:"),
    st.Page("views/tracker.py", title="Application tracker", icon=":material/view_kanban:"),
]
help_pages = [
    st.Page("views/privacy.py", title="Privacy", icon=":material/lock:"),
]

menu = {"": start}
if signed_in:
    menu["About me"] = about_me
    jobs += my_jobs
else:
    # Visitors who open a private address are asked to sign in. Without these,
    # Streamlit would say "Page not found". They are not shown in the menu.
    start += [
        st.Page(require_sign_in, title=p.title, url_path=p.url_path, visibility="hidden")
        for p in about_me + my_jobs
    ]
menu["Jobs"] = jobs
menu["Help"] = help_pages

page = st.navigation(menu, expanded=True)
if SOURCE_URL:
    st.sidebar.link_button("Source code", SOURCE_URL)
page.run()
