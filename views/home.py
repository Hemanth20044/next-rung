import streamlit as st

from services.database import current_user
from settings import APP_NAME, TAGLINE

st.title(f"🪜 {APP_NAME}")
st.subheader(TAGLINE)

st.write(
    "See how your resume compares with a real job, learn what is missing, and keep "
    "track of your applications."
)

if current_user():
    st.page_link("views/import_resume.py", label="Build my profile from a resume", icon="📥")
    st.page_link("views/job_match.py", label="Compare my resume with a job", icon="🎯")
    st.page_link("views/find_jobs.py", label="Find jobs and internships", icon="🔎")
    st.page_link("views/tracker.py", label="See my applications and deadlines", icon="🗂️")
else:
    st.page_link("views/demo.py", label="Try a sample, no account needed", icon="🧪")
    st.page_link("views/account.py", label="Sign in or create an account", icon="🔑")
    st.page_link("views/find_jobs.py", label="Browse company job boards", icon="🔎")
st.page_link("views/privacy.py", label="How your information is handled", icon="🔒")
