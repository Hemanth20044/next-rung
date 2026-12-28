import streamlit as st

from services.database import DatabaseError, delete_item, list_items
from settings import CATEGORIES


def remove(item_id: str) -> None:
    try:
        delete_item(item_id)
    except DatabaseError as error:
        st.session_state.profile_error = str(error)


st.title("My profile")
if problem := st.session_state.pop("profile_error", None):
    st.error(problem)

try:
    items = list_items()
except DatabaseError as error:
    st.error(str(error))
    st.stop()

if not items:
    st.write("You have not saved anything yet.")
    st.page_link("views/import_resume.py", label="Build my profile", icon="📥")

for category, heading in CATEGORIES.items():
    found = [item for item in items if item["category"] == category]
    if not found:
        continue
    st.header(heading)
    for item in found:
        with st.container(border=True):
            # st.text shows saved words exactly, without treating them as formatting.
            st.text(item["title"])
            if item["details"]:
                st.text(item["details"])
            st.button(
                "Remove",
                key=f"remove-{item['id']}",
                help=f"Remove this {heading.lower()} item",
                on_click=remove,
                args=(item["id"],),
            )
