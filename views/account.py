import streamlit as st

from services.database import (
    DatabaseError,
    current_user,
    delete_account,
    delete_all_items,
    sign_in,
    sign_out,
    sign_up,
)
from services.password_reset import send_link
from settings import MIN_PASSWORD, STAY_SIGNED_IN_DAYS

SIGN_IN, CREATE, FORGOT = "Sign in", "Create account", "Forgot password"

st.title("Account")
if problem := st.session_state.pop("account_error", None):
    st.error(problem)
if st.session_state.pop("account_deleted", False):
    st.success("Your account and everything you saved are deleted.")
user = current_user()

if not user:
    choice = st.segmented_control(
        "What would you like to do?",
        [SIGN_IN, CREATE, FORGOT],
        default=SIGN_IN,
        required=True,
    )
    with st.form("login"):
        email = st.text_input("Email", autocomplete="email")
        password = ""
        if choice != FORGOT:
            password = st.text_input(
                "Password",
                type="password",
                autocomplete="current-password" if choice == SIGN_IN else "new-password",
                help=f"For a new account, use at least {MIN_PASSWORD} characters.",
            )
        keep = choice != FORGOT and st.checkbox(
            "Keep me signed in on this device",
            help=f"For {STAY_SIGNED_IN_DAYS} days. Leave this off on a shared computer. "
            "Without it, you stay signed in until you close the browser.",
        )
        submitted = st.form_submit_button(
            "Email me a reset link" if choice == FORGOT else choice, type="primary"
        )

    st.page_link("views/privacy.py", label="Read the privacy page first", icon=":material/lock:")

    if submitted:
        email = email.strip()
        try:
            if not email:
                st.error("Enter your email.")
            elif choice == FORGOT:
                send_link(email, st.context.url)
                st.success(
                    "If that address has an account, a reset link is on its way. Use "
                    "it within an hour."
                )
            elif not password:
                st.error("Enter your password.")
            elif choice == SIGN_IN:
                sign_in(email, password, keep)
                st.rerun()
            elif len(password) < MIN_PASSWORD:
                st.error(f"Use at least {MIN_PASSWORD} characters for your password.")
            elif sign_up(email, password, keep):
                st.rerun()
            else:
                st.success(
                    "Check your email for a confirmation link. After clicking it, "
                    "come back here and sign in. No email? You may already have an "
                    "account, so try signing in."
                )
        except DatabaseError as error:
            st.error(str(error))
    st.stop()

st.text(f"Signed in as {user['email']}")
st.button("Sign out", on_click=sign_out)

st.header("Delete my data")
st.write(
    "This permanently deletes everything you saved, including tracked applications. "
    "Your login stays, so you can still sign in."
)
with st.form("delete", clear_on_submit=True):
    sure = st.checkbox("I understand this cannot be undone")
    if st.form_submit_button("Delete my data"):
        if not sure:
            st.error("Tick the box first.")
        else:
            try:
                count = delete_all_items()
                for name in ("draft", "match", "plans", "startups", "tailored"):
                    st.session_state.pop(name, None)
                st.success(f"Done. Saved items deleted: {count}.")
            except DatabaseError as error:
                st.error(str(error))

st.header("Delete my account")
st.write(
    "This permanently deletes your login, your email address and everything you saved. "
    "It cannot recall text already sent to Gemini."
)
with st.form("delete-account", clear_on_submit=True):
    password = st.text_input(
        "Your password", type="password", autocomplete="current-password"
    )
    if st.form_submit_button("Delete my account forever"):
        if not password:
            st.error("Enter your password to confirm.")
        else:
            try:
                delete_account(password)
            except DatabaseError as error:
                st.error(str(error))
            else:
                st.session_state.account_deleted = True
                st.rerun()
