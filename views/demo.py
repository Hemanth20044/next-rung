import streamlit as st

from components import show_match, show_plans
from sample import ADVERT, EXTRAS, JOB_TITLE, PERSON, PLANS, PROFILE, compare
from services.database import current_user
from services.match import profile_lines, score_match

st.title("Try a sample")
st.info(
    f"{PERSON} and this job are invented, and the results were written by hand. "
    "Nothing here uses AI, needs an account or saves anything."
)

with st.expander(f"The sample profile: {PERSON}"):
    for line in profile_lines(PROFILE):
        st.text(line)
with st.expander(f"The sample job: {JOB_TITLE}"):
    st.text(ADVERT)

st.header("What if Maya adds something?")
added = st.pills(
    "Click to add proof and watch the match change", list(EXTRAS), selection_mode="multi"
)

before, results = compare([]), compare(added)
if added:
    old, new = (score_match(r)["total"] for r in (before, results))
    st.success(f"The resume match went from {old} to {new}.")

show_match(results)

missing = {r["text"] for r in results if r["status"] == "missing"}
st.header("Sample learning plan")
show_plans([plan for plan in PLANS if plan["requirement"] in missing])

if not current_user():
    st.header("Use your own resume")
    st.page_link("views/account.py", label="Sign in or create an account", icon=":material/key:")
st.page_link("views/privacy.py", label="How your information is handled", icon=":material/lock:")
