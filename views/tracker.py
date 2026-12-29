from datetime import date, datetime
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

import streamlit as st

from services.database import (
    DatabaseError,
    add_application,
    delete_application,
    list_applications,
    update_application,
)
from services.tracker import STATUSES, days_left, deadline_label, in_order


def today_for_user() -> date:
    """Today where the person is, which can differ from where the app runs."""
    try:
        return datetime.now(ZoneInfo(st.context.timezone)).date()
    except (TypeError, ValueError, ZoneInfoNotFoundError):
        return date.today()


def change(action, *args) -> None:
    try:
        action(*args)
    except DatabaseError as error:
        st.session_state.tracker_error = str(error)


def fields(key: str, current: dict) -> dict:
    """Draw the form boxes and return what is in them."""
    deadline = current.get("deadline")
    values = {
        "title": st.text_input(
            "Job title", current.get("title", ""), max_chars=200, key=f"title-{key}", autocomplete="off"
        ).strip(),
        "company": st.text_input(
            "Company", current.get("company", ""), max_chars=200, key=f"company-{key}", autocomplete="off"
        ).strip(),
        "status": st.selectbox(
            "Status",
            list(STATUSES),
            index=list(STATUSES).index(current.get("status", "saved")),
            format_func=STATUSES.get,
            key=f"status-{key}",
        ),
        "next_step": st.text_input(
            "Next step",
            current.get("next_step", ""),
            max_chars=200,
            placeholder="Send application",
            key=f"step-{key}",
            autocomplete="off",
        ).strip(),
    }
    chosen = st.date_input(
        "Deadline for the next step (optional)",
        date.fromisoformat(deadline) if deadline else None,
        key=f"deadline-{key}",
    )
    values["deadline"] = chosen.isoformat() if chosen else None
    values["notes"] = st.text_area(
        "Notes", current.get("notes", ""), max_chars=2000, key=f"notes-{key}"
    ).strip()
    return values


st.title("Application tracker")
if problem := st.session_state.pop("tracker_error", None):
    st.error(problem)

try:
    applications = list_applications()
except DatabaseError as error:
    st.error(str(error))
    st.stop()

today = today_for_user()
overdue = [a for a in applications if (days_left(a, today) or 0) < 0]
if overdue:
    st.error(
        "Do the next step, or give it a new deadline.", title=f"Overdue: {len(overdue)}"
    )

turn = st.session_state.setdefault("tracker_turn", 0)
with st.expander("Add an application", expanded=not applications), st.form(f"add-{turn}"):
    values = fields(f"new-{turn}", {})
    if st.form_submit_button("Add", type="primary"):
        if not values["title"]:
            st.error("Give the job a title first.")
        else:
            try:
                add_application(values)
            except DatabaseError as error:
                st.error(str(error))
            else:
                st.session_state.tracker_turn = turn + 1
                st.rerun()

for item in in_order(applications, today):
    with st.container(border=True):
        late = deadline_label(days_left(item, today))
        colour = "red" if "Overdue" in late else "orange" if "🟠" in late else "gray"
        st.caption(STATUSES[item["status"]])
        st.text(" · ".join(part for part in (item["title"], item["company"]) if part))
        if late:
            st.markdown(f":{colour}[**{late}**] ({item['deadline']})")
        if item["next_step"]:
            st.text(f"Next: {item['next_step']}")
        if item["deadline"] or item["next_step"]:
            st.button(
                "Step done",
                key=f"done-{item['id']}",
                help="Clears this step and its deadline",
                on_click=change,
                args=(update_application, item["id"], {"next_step": "", "deadline": None}),
            )
        if item["notes"]:
            st.text(item["notes"])
        if item["approved_text"]:
            with st.expander("Approved text"):
                st.code(item["approved_text"], language=None, wrap_lines=True)
        with st.expander("Edit"):
            with st.form(f"edit-{item['id']}"):
                values = fields(item["id"], item)
                if st.form_submit_button("Save changes"):
                    if not values["title"]:
                        st.error("Give the job a title first.")
                    else:
                        change(update_application, item["id"], values)
                        st.rerun()
            st.button(
                "Delete this application",
                key=f"delete-{item['id']}",
                on_click=change,
                args=(delete_application, item["id"]),
            )
