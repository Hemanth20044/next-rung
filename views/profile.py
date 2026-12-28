import streamlit as st

from components import extra_boxes
from services.database import DatabaseError, delete_item, list_items, update_extras
from services.details import EXTRAS, clean_extras, date_line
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
    st.page_link("views/import_resume.py", label="Build my profile", icon=":material/person_add:")

for category, heading in CATEGORIES.items():
    found = [item for item in items if item["category"] == category]
    if not found:
        continue
    st.header(heading)
    for item in found:
        with st.container(border=True):
            # st.text shows saved words exactly, without treating them as formatting.
            st.text(item["title"])
            if dates := date_line(item):
                st.caption(dates)
            if item["details"]:
                st.text(item["details"])
            links = {
                name: item[field]
                for field, name in EXTRAS["projects"].items()
                if item.get(field)
            }
            if links:
                with st.container(horizontal=True):
                    for name, url in links.items():
                        st.link_button(name, url)
            if category in EXTRAS:
                label = "Edit links" if category == "projects" else "Edit dates"
                with st.expander(label), st.form(f"edit-{item['id']}", border=False):
                    typed = extra_boxes(category, item, item["id"])
                    if st.form_submit_button("Save"):
                        try:
                            update_extras(item["id"], clean_extras(category, typed))
                        except (ValueError, DatabaseError) as error:
                            st.error(str(error))
                        else:
                            st.rerun()
            st.button(
                "Remove",
                key=f"remove-{item['id']}",
                help=f"Remove this {heading.lower()} item",
                on_click=remove,
                args=(item["id"],),
            )
