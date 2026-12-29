from uuid import uuid4

import streamlit as st

from components import load_lines
from services.ai import AIError, draft_application
from services.database import DatabaseError, list_matches, save_approved_text
from services.drafts import (
    NOT_CHECKED,
    apply_edits,
    approve,
    approved_text,
    check_pieces,
    new_piece,
)
from settings import AI_NOTE

st.title("Tailored drafts")
st.write(
    "Draft resume bullets and an email for a saved job, using only your profile and "
    "proof. You approve each part. This app never sends anything to an employer."
)

if note := st.session_state.pop("drafts_note", None):
    getattr(st, note[0])(note[1])

work = st.session_state.get("tailored")  # Also filled in by the Find startups page

if not work:
    try:
        matches = list_matches()
    except DatabaseError as error:
        st.error(str(error))
        st.stop()
    if not matches:
        st.write("Save a match for the job first, or write to a startup.")
        st.page_link("views/job_match.py", label="Compare my resume with a job", icon=":material/target:")
        st.page_link("views/startups.py", label="Find startups", icon=":material/rocket_launch:")
        st.stop()
    jobs = {match["job_id"]: match for match in matches}  # The latest match for each job

    st.caption(AI_NOTE)
    with st.form("start"):
        job_id = st.selectbox(
            "Saved job", list(jobs), format_func=lambda job: jobs[job]["job_title"]
        )
        company = st.text_input("Company (optional)", max_chars=200, autocomplete="off")
        start = st.form_submit_button("Write drafts", type="primary")
    if not start:
        st.stop()

    title = jobs[job_id]["job_title"]
    company = company.strip()
    job = f"{title} at {company}" if company else title
    try:
        with st.spinner("Writing, then checking every claim..."):
            facts = load_lines("profile", None)
            if not facts:
                st.error("Your profile is empty. Build it first.")
                st.stop()
            needs = [r["text"] for r in jobs[job_id]["requirements"]]
            draft = draft_application(facts, job, needs)
            pieces = [new_piece("bullet", text) for text in draft["bullets"]]
            pieces.append(new_piece("email", draft["email"]))
            check_pieces(pieces, facts, job)
    except (AIError, DatabaseError) as error:
        st.error(str(error))
        st.stop()
    st.session_state.tailored = {
        "id": uuid4().hex,
        "turn": 0,
        "job_id": job_id,
        "title": title,
        "company": company,
        "job": job,
        "pieces": pieces,
    }
    st.rerun()

st.header(work.get("heading") or work["job"])
st.write(
    "Edit anything you like. Edited text is checked again before you can approve it. "
    "Empty a box to remove it."
)

texts, wanted = [], []
with st.form("review"):
    for number, piece in enumerate(work["pieces"], 1):
        key = f"{work['id']}-{work['turn']}-{number}"
        name = "Email" if piece["kind"] == "email" else f"Resume bullet {number}"
        with st.container(border=True):
            texts.append(
                st.text_area(
                    name,
                    piece["text"],
                    max_chars=5000 if piece["kind"] == "email" else 500,
                    height=320 if piece["kind"] == "email" else 80,
                    key=f"text-{key}",
                )
            )
            if piece["problems"]:
                st.error(
                    "Edit it, or add the missing fact to your profile or proof.",
                    title="Unsupported: cannot be approved yet",
                )
                for problem in piece["problems"]:
                    st.text(f"• {problem}")
            if piece["support"]:
                with st.expander("Facts behind this"):
                    for line in piece["support"]:
                        st.text(line)
            wanted.append(
                st.checkbox(
                    f"I checked {name.lower()} and it is true",
                    piece["approved"],
                    disabled=bool(piece["problems"]),
                    key=f"approve-{key}",
                )
            )
    with st.container(horizontal=True):
        save = st.form_submit_button("Save edits and approvals", type="primary")
        recheck = st.form_submit_button("Check everything again")

if save or recheck:
    for piece, tick in zip(work["pieces"], wanted, strict=True):
        approve(piece, tick)
    work["pieces"] = apply_edits(work["pieces"], texts)
    work["turn"] += 1
    due = [p for p in work["pieces"] if recheck or p["problems"] == [NOT_CHECKED]]
    if due:
        for piece in due:  # Stays blocked if the check below fails.
            piece.update(problems=[NOT_CHECKED], support=[], approved=False)
        try:
            with st.spinner("Checking claims..."):
                check_pieces(due, load_lines("profile", None), work["job"])
            note = ("info", "Checked. Read the results, then approve what is true.")
        except (AIError, DatabaseError) as error:
            note = ("error", f"{error} Unchecked text cannot be approved.")
        st.session_state.drafts_note = note
    st.rerun()

final = approved_text(work["pieces"])
st.header("Approved text")
if not final:
    st.write("Nothing is approved yet.")
else:
    st.write("Copy this yourself. Replace anything in [square brackets] first.")
    st.code(final, language=None, wrap_lines=True)
    if st.button("Save approved text to tracker"):
        try:
            save_approved_text(work["job_id"], work["title"], work["company"], final)
            st.success("Saved to your tracker.")
            st.page_link("views/tracker.py", label="Open tracker", icon=":material/view_kanban:")
        except DatabaseError as error:
            st.error(str(error))

if st.button("Discard and start again"):
    del st.session_state["tailored"]
    st.rerun()
