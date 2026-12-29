from datetime import date
from uuid import uuid4

import streamlit as st

from components import load_lines
from services.ai import AIError, draft_cold_email
from services.database import DatabaseError, MissingTableError, list_applications
from services.drafts import check_pieces, new_piece
from services.startups import (
    PLACES,
    StartupsError,
    fetch_startups,
    find_startups,
    keep,
    purpose,
)
from settings import AI_NOTE, STARTUPS_PER_SEARCH


def write_email(startup: dict, lines: list[str]) -> None:
    """Draft and check an email, then hand it to the Tailored drafts page."""
    piece = new_piece("email", draft_cold_email(lines, startup["name"], startup["about"]))
    check_pieces([piece], lines, purpose(startup))
    st.session_state.tailored = {
        "id": uuid4().hex,
        "turn": 0,
        "job_id": startup["id"],
        "title": "Cold email",
        "company": startup["name"],
        "job": purpose(startup),
        "heading": f"Email to {startup['name']}",
        "pieces": [piece],
    }


st.title("Find startups")
st.write(
    "Find new startups that fit your profile, and write to them even if they have not "
    "advertised a job. They come from the public directory of Y Combinator, an investor "
    "that funds every startup it lists."
)

try:
    lines = load_lines("profile", None)
except DatabaseError as error:
    st.error(str(error))
    st.stop()
if not lines:
    st.write("Build your profile first, so there is something to match.")
    st.page_link("views/import_resume.py", label="Build my profile", icon=":material/person_add:")
    st.stop()

try:
    tracked = {application["job_id"] for application in list_applications()}
except MissingTableError:
    tracked = set()
except DatabaseError as error:
    st.error(str(error))
    st.stop()

st.caption(AI_NOTE)
with st.form("startup-search"):
    wanted = st.text_input(
        "What work do you want? (optional)",
        placeholder="Backend internship, health or education",
        max_chars=150,
        autocomplete="off",
    )
    place = st.selectbox("Where", list(PLACES), format_func=PLACES.get)
    hiring = st.checkbox("Only startups that say they are hiring")
    if st.form_submit_button("Find startups", type="primary"):
        st.session_state.startups = {
            "wanted": wanted.strip(),
            "place": place,
            "hiring": hiring,
            "found": [],
            "due": True,
        }

search = st.session_state.get("startups")
if not search:
    st.stop()

if search["due"]:
    search["due"] = False  # First, so a failed search is not repeated by itself.
    skip = tracked | {startup["id"] for startup in search["found"]}
    try:
        with st.spinner("Reading the directory, then choosing..."):
            options = [
                startup
                for startup in fetch_startups(date.today().year - 1)
                if startup["id"] not in skip
                and keep(startup, search["place"], search["hiring"])
            ]
            picks = find_startups(options, lines, search["wanted"])
    except (StartupsError, AIError) as error:
        st.error(str(error))
    else:
        search["options"] = len(options)
        search["found"] += picks
        if not picks:
            st.info("No good fit was found. Try another place, or describe the work differently.")

found = search["found"]
if "options" in search:
    st.caption(
        f"Startups that matched your filters: {search['options']}. Most of this directory "
        "is in the United States, so other places have few. Ones in your tracker are left out."
    )

busy = "tailored" in st.session_state
if busy and found:
    st.info("You have a draft open. Finish or discard it before writing another.")
    st.page_link("views/drafts.py", label="Open my draft", icon=":material/edit_note:")

for startup in found:
    with st.container(border=True):
        # st.text shows outside words exactly, without treating them as formatting.
        st.text(startup["name"])
        st.text(startup["about"])
        facts = [startup["place"], startup["batch"] and f"Joined {startup['batch']}"]
        facts.append(f"Team of {startup['team']}" if startup["team"] else "")
        facts.append("Says it is hiring" if startup["hiring"] else "")
        st.caption("Details from the directory")
        st.text(" · ".join(fact for fact in facts if fact))
        st.caption("Why you (written by AI, so check it)")
        st.text(startup["why"])
        st.caption("From your profile")
        st.text(startup["fact"])
        with st.container(horizontal=True):
            if startup["website"]:
                st.link_button("Website", startup["website"])
            st.link_button("Founders and jobs", startup["page"])
            write = st.button("Write an email", key=f"write-{startup['id']}", disabled=busy)
        if write:
            try:
                with st.spinner("Writing, then checking every claim..."):
                    write_email(startup, lines)
            except AIError as error:
                st.error(str(error))
            else:
                st.switch_page("views/drafts.py")

if found:
    st.caption(
        "This app does not look up or guess email addresses. Find the founders' names on "
        "the directory page and a contact on their website, and send the email yourself."
    )
    if st.button(f"Find {STARTUPS_PER_SEARCH} more"):
        search["due"] = True
        st.rerun()
