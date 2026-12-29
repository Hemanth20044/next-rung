from uuid import uuid4

import streamlit as st

from components import (
    load_lines,
    pick_source,
    require_sign_in,
    show_learning_plan,
    show_match,
)
from services.ai import AIError, compare_job
from services.database import DatabaseError, save_match
from services.match import attach_evidence
from services.pdf import PDFError
from settings import AI_NOTE, MAX_JOB_CHARS, MIN_JOB_CHARS

st.title("Resume match")
st.write("See which of a job's requirements your resume shows, and which it doesn't.")
require_sign_in()
st.caption(AI_NOTE)

source = pick_source()

with st.form("job"):
    upload = None
    if source == "pdf":
        upload = st.file_uploader("Your resume (PDF, up to 5 MB)", type="pdf")
    job = st.text_area(
        "Job description",
        height=250,
        max_chars=MAX_JOB_CHARS,
        placeholder="Paste the whole job advert here",
    )
    compare = st.form_submit_button("Compare", type="primary")

if compare:
    st.session_state.pop("match", None)
    if not job.strip():
        st.error("Paste a job description first.")
    elif len(job.strip()) < MIN_JOB_CHARS:
        st.error("That is too short to compare. Paste the whole advert.")
    elif source == "pdf" and not upload:
        st.error("Choose a PDF resume first.")
    else:
        try:
            with st.spinner("Comparing..."):
                lines = load_lines(source, upload)
                if lines:
                    st.session_state.match = {
                        "id": str(uuid4()),
                        "source": source,
                        "requirements": attach_evidence(compare_job(lines, job), lines),
                        "saved": False,
                    }
                else:
                    st.error("Your saved profile is empty. Build it first, or use a PDF.")
        except (PDFError, AIError, DatabaseError) as error:
            st.error(str(error))

match = st.session_state.get("match")
if not match:
    st.stop()

show_match(match["requirements"])
show_learning_plan(match["requirements"], match["id"])

st.header("Track your progress")
if match["saved"]:
    st.success("Saved. Match again whenever you have something new to show.")
    st.page_link("views/progress.py", label="Open my progress", icon=":material/trending_up:")
else:
    st.write(
        "Save the requirements, results and supporting lines so you can match again "
        "later. The full advert is not saved."
    )
    with st.form("save"):
        title = st.text_input("Name this job", placeholder="Junior data analyst", max_chars=200, autocomplete="off")
        if st.form_submit_button("Save this match"):
            if not title.strip():
                st.error("Give the job a name first.")
            else:
                try:
                    save_match(
                        match["id"], title.strip(), match["source"], match["requirements"]
                    )
                except DatabaseError as error:
                    st.error(str(error))
                else:
                    match["saved"] = True
                    st.rerun()
