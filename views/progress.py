import streamlit as st

from components import (
    SOURCES,
    STATUS_LABELS,
    load_lines,
    pick_source,
    show_learning_plan,
    show_match,
)
from services.ai import AIError, recheck_requirements
from services.database import DatabaseError, delete_job, list_matches, save_match
from services.match import attach_evidence, changes, score_match
from services.pdf import PDFError
from settings import AI_WARNING


def remove(job_id: str) -> None:
    try:
        delete_job(job_id)
    except DatabaseError as error:
        st.session_state.progress_error = str(error)


st.title("My progress")
if problem := st.session_state.pop("progress_error", None):
    st.error(problem)

try:
    matches = list_matches()
except DatabaseError as error:
    st.error(str(error))
    st.stop()

if not matches:
    st.write("Save a match first. Then you can match again here and compare scores.")
    st.page_link("views/job_match.py", label="Compare my resume with a job", icon="🎯")
    st.stop()

jobs = {}
for saved in matches:  # Oldest first
    jobs.setdefault(saved["job_id"], []).append(saved)

job_id = st.selectbox(
    "Job", list(jobs), format_func=lambda job: jobs[job][0]["job_title"], key="progress_job"
)
runs = jobs[job_id]
latest = runs[-1]
scores = [score_match(run["requirements"])["total"] for run in runs]

if len(runs) > 1:
    before = runs[-2]
    st.header("Since your last match")
    with st.container(horizontal=True):
        st.metric("Before", f"{scores[-2]} / 100")
        st.metric("Now", f"{scores[-1]} / 100", delta=f"{scores[-1] - scores[-2]} points")
    if before["source"] != latest["source"]:
        st.warning(
            "One match used your saved profile and the other used a PDF, so part of "
            "the difference may come from that."
        )
    changed = changes(before["requirements"], latest["requirements"])
    if not changed:
        st.write("No requirement changed.")
    for change in changed:
        with st.container(border=True):
            old, new = STATUS_LABELS[change["before"]], STATUS_LABELS[change["after"]]
            st.markdown(f"{old} → **{new}**")
            st.text(change["text"])
            if change["evidence"]:
                st.caption("Supporting resume line")
                st.text(change["evidence"])

    st.subheader("All matches")
    st.table(
        [
            {
                "Date": run["created_at"][:10],
                "Resume match": f"{score} / 100",
                "Compared with": SOURCES[run["source"]],
            }
            for run, score in zip(runs, scores, strict=True)
        ]
    )

st.header("Match again")
st.write(
    "This checks the same requirements against your resume and proof as they are now, "
    "then saves the new result."
)
st.warning(AI_WARNING, title="Before you match")
source = pick_source()
with st.form("again"):
    upload = None
    if source == "pdf":
        upload = st.file_uploader("Your resume (PDF, up to 5 MB)", type="pdf")
    again = st.form_submit_button("Match again and save", type="primary")

if again:
    if source == "pdf" and not upload:
        st.error("Choose a PDF resume first.")
    else:
        try:
            with st.spinner("Comparing..."):
                lines = load_lines(source, upload)
                if lines:
                    checked = recheck_requirements(lines, latest["requirements"])
                    save_match(
                        job_id, latest["job_title"], source, attach_evidence(checked, lines)
                    )
        except (PDFError, AIError, DatabaseError) as error:
            st.error(str(error))
        else:
            if lines:
                st.rerun()
            st.error("Your saved profile is empty. Build it first, or use a PDF.")

st.header("Latest result")
show_match(latest["requirements"])
show_learning_plan(latest["requirements"], latest["id"])

st.header("Remove this job")
st.button("Delete this job and its scores", on_click=remove, args=(job_id,))
