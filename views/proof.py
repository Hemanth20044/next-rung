import streamlit as st

from services.database import (
    DatabaseError,
    add_proof,
    current_user,
    delete_proof,
    list_proof,
    set_link_result,
)
from services.links import LinkError, check_link
from services.limits import LimitError, use
from services.match import proof_label

KINDS = {"project": "Project", "link": "Link", "certificate": "Certificate"}


def remove(item_id: str) -> None:
    try:
        delete_proof(item_id)
    except DatabaseError as error:
        st.session_state.proof_note = ("error", str(error))


def try_link(url: str) -> tuple[bool, str]:
    use("links", current_user()["id"])
    try:
        check_link(url)
    except LinkError as error:
        return False, f"{error} It is labelled My claim."
    return True, "The link opened. It is labelled Link works."


def recheck(item_id: str, url: str) -> None:
    try:
        works, message = try_link(url)
    except LimitError as error:
        st.session_state.proof_note = ("error", str(error))  # The label stays as it was.
        return
    try:
        set_link_result(item_id, works)
        st.session_state.proof_note = ("success" if works else "warning", message)
    except DatabaseError as error:
        st.session_state.proof_note = ("error", str(error))


st.title("My proof")
st.write("Add things you have made or earned. They count the next time you match.")
st.caption(
    "**My claim** means you told the app about it. **Link works** means the app "
    "opened the link on the date shown. Neither one shows that the work is yours or "
    "that the claim is true."
)
st.caption("What you add here is sent to Gemini when you run a match. Web links are not.")

if note := st.session_state.pop("proof_note", None):
    getattr(st, note[0])(note[1])

# A new number gives an empty form after each successful save.
turn = st.session_state.setdefault("proof_turn", 0)
with st.form(f"proof-{turn}"):
    kind = st.segmented_control(
        "What are you adding?",
        list(KINDS),
        format_func=KINDS.get,
        default="project",
        required=True,
    )
    title = st.text_input("Title", max_chars=200, autocomplete="off")
    details = st.text_area(
        "What does it show?",
        max_chars=1000,
        placeholder="Which skills you used and what you did",
    )
    url = st.text_input("Web link (optional, except for Link)", max_chars=2000, autocomplete="off")
    submitted = st.form_submit_button("Add", type="primary")

if submitted:
    title, url = title.strip(), url.strip()
    if not title:
        st.error("Give it a title first.")
    elif kind == "link" and not url:
        st.error("Paste the web link first.")
    elif url and not url.lower().startswith(("https://", "http://")):
        st.error("Links must start with https:// or http://.")
    else:
        works, message = False, "Added. It is labelled My claim."
        if url:
            with st.spinner("Opening the link..."):
                try:
                    works, message = try_link(url)
                except LimitError as error:
                    message = f"{error} It is labelled My claim for now."
        try:
            add_proof(kind, title, details.strip(), url or None, works)
        except DatabaseError as error:
            st.error(str(error))
        else:
            st.session_state.proof_turn = turn + 1
            good = works or not url
            st.session_state.proof_note = ("success" if good else "warning", message)
            st.rerun()

try:
    items = list_proof()
except DatabaseError as error:
    st.error(str(error))
    st.stop()

for item in items:
    with st.container(border=True):
        label = proof_label(item)
        checked = f", checked {item['link_worked_at'][:10]}" if item["link_worked_at"] else ""
        st.caption(f"{KINDS[item['kind']]} · {label}{checked}")
        st.text(item["title"])
        if item["details"]:
            st.text(item["details"])
        with st.container(horizontal=True):
            if item["url"]:
                st.link_button("Open link", item["url"])
                st.button(
                    "Check link again",
                    key=f"check-{item['id']}",
                    on_click=recheck,
                    args=(item["id"], item["url"]),
                )
            st.button(
                "Remove", key=f"remove-{item['id']}", on_click=remove, args=(item["id"],)
            )
