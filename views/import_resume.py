from uuid import uuid4

import streamlit as st

from components import extra_boxes
from services.ai import MAX_DETAILS, MAX_TITLE, AIError, extract_resume
from services.database import DatabaseError, save_items
from services.details import clean_extras
from services.pdf import PDFError, read_links, read_pdf
from settings import AI_NOTE, CATEGORIES

st.title("Build my profile")

if saved := st.session_state.pop("saved_count", None):
    st.success(f"Items saved to your profile: {saved}.")
    st.page_link("views/profile.py", label="See my profile", icon=":material/person:")
    st.page_link("views/startups.py", label="Find startups that fit me", icon=":material/rocket_launch:")

draft = st.session_state.get("draft")

if not draft:
    st.write("Upload your resume. You choose what is saved in the next step.")
    st.caption(AI_NOTE)
    upload = st.file_uploader("Your resume (PDF, up to 5 MB)", type="pdf")

    if st.button("Send to Gemini and read", type="primary", disabled=not upload):
        try:
            with st.spinner("Reading your resume..."):
                data = upload.getvalue()
                items = extract_resume(read_pdf(data), read_links(data))
        except (PDFError, AIError) as error:
            st.error(str(error))
        else:
            st.session_state.draft = {"id": uuid4().hex, "items": items}
            st.rerun()
    st.stop()

# Nothing below reaches the database until the person ticks it and clicks save.
st.write(
    "Nothing is saved yet. Tick what you want to keep and correct any mistakes. "
    "Everything you leave unticked is thrown away."
)
approved, problems = [], []

with st.form("review"):
    for category, heading in CATEGORIES.items():
        found = [
            (number, item)
            for number, item in enumerate(draft["items"])
            if item["category"] == category
        ]
        if not found:
            continue
        st.subheader(heading)

        if category == "skills":
            chosen = st.pills(
                "Click the skills to keep",
                [item["title"] for _, item in found],
                selection_mode="multi",
                key=f"skills-{draft['id']}",
            )
            approved += [
                {"category": "skills", "title": skill, "details": ""} for skill in chosen
            ]
            continue

        for number, item in found:
            key = f"{draft['id']}-{number}"
            with st.container(border=True):
                keep = st.checkbox(f"Keep {heading.lower()} item {number + 1}", key=f"keep-{key}")
                title = st.text_input(
                    "Title", item["title"], max_chars=MAX_TITLE, key=f"title-{key}", autocomplete="off"
                )
                details = st.text_area(
                    "Details", item["details"], max_chars=MAX_DETAILS, key=f"details-{key}"
                )
                typed = extra_boxes(category, item, key)
            if keep:
                try:
                    extras = clean_extras(category, typed)
                except ValueError as error:
                    problems.append(f"{title.strip()}: {error}")
                    extras = {}
                approved.append(
                    {
                        "category": category,
                        "title": title.strip(),
                        "details": details.strip(),
                    }
                    | {name: value for name, value in extras.items() if value}
                )

    save = st.form_submit_button("Save what I ticked", type="primary")

if save:
    if not approved:
        st.error("Tick at least one item, or discard them all.")
    elif not all(item["title"] for item in approved):
        st.error("Every item you keep needs a title.")
    elif problems:
        for problem in problems:
            st.error("Correct this, then save again.", title="Check a link or date")
            st.text(problem)
    else:
        try:
            st.session_state.saved_count = save_items(approved)
        except DatabaseError as error:
            st.error(str(error))
        else:
            del st.session_state["draft"]
            st.rerun()

if st.button("Discard everything"):
    del st.session_state["draft"]
    st.rerun()
