import streamlit as st

from services.database import DatabaseError, sign_out
from services.password_reset import set_password
from settings import MIN_PASSWORD

st.title("Choose a new password")
with st.form("new-password"):
    first = st.text_input(
        f"New password, at least {MIN_PASSWORD} characters",
        type="password",
        autocomplete="new-password",
    )
    second = st.text_input("Type it again", type="password", autocomplete="new-password")
    if st.form_submit_button("Save new password", type="primary"):
        if len(first) < MIN_PASSWORD:
            st.error(f"Use at least {MIN_PASSWORD} characters.")
        elif first != second:
            st.error("The two passwords are different.")
        else:
            try:
                set_password(first)
            except DatabaseError as error:
                st.error(str(error))
            else:
                st.rerun()
st.button("Cancel", on_click=sign_out)
