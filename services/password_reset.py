"""Password reset by email link.

The link only works together with a secret that stays in this app's memory, so an
email link on its own is not enough. Links stop working if the app restarts.
"""

import secrets
import threading
import time
from urllib.parse import urlsplit

import httpx
import streamlit as st
from supabase_auth.errors import AuthError

from services.database import DatabaseError, _auth_problem, _new_client, _remember
from services.limits import LimitError, scrambled, use

KEEP_SECONDS, KEEP_MOST = 3600, 200
OLD_LINK = "That link is old or was already used. Ask for a new one."


@st.cache_resource
def waiting() -> dict:
    return {"lock": threading.Lock(), "clients": {}}


def _store(client) -> str:
    link_id, now, box = secrets.token_urlsafe(24), time.time(), waiting()
    with box["lock"]:
        fresh = {k: v for k, v in box["clients"].items() if v[0] > now - KEEP_SECONDS}
        while len(fresh) >= KEEP_MOST:
            fresh.pop(next(iter(fresh)))
        box["clients"] = fresh | {link_id: (now, client)}
    return link_id


def _take(link_id: str):
    box = waiting()
    with box["lock"]:
        when, client = box["clients"].pop(link_id, (0, None))
    return client if when > time.time() - KEEP_SECONDS else None


def send_link(email: str, page_url: str) -> None:
    """Email a reset link. Never says whether the address has an account."""
    try:
        use("resets", scrambled(email))
    except LimitError as error:
        raise DatabaseError(str(error)) from error
    client = _new_client()
    address = urlsplit(page_url)
    link_id = _store(client)
    # Supabase refuses addresses that are not on its Redirect URLs list.
    back = f"{address.scheme}://{address.netloc}/?reset={link_id}"
    try:
        client.auth.reset_password_for_email(email, {"redirect_to": back})
    except AuthError as error:
        raise _auth_problem(error) from error


def open_link(link_id: str, code: str) -> None:
    """Turn a clicked link into permission to choose a new password, once."""
    client = _take(link_id)
    if client is None:
        raise DatabaseError(OLD_LINK)
    try:
        client.auth.exchange_code_for_session({"auth_code": code})
    except AuthError as error:
        raise DatabaseError(OLD_LINK) from error
    st.session_state.clear()
    st.session_state.recovery = client


def set_password(password: str) -> None:
    client = st.session_state.recovery
    try:
        user = client.auth.update_user({"password": password}).user
    except AuthError as error:
        raise _auth_problem(error) from error
    try:
        client.auth.sign_out({"scope": "others"})  # Whoever else was signed in.
    except (AuthError, httpx.HTTPError):
        pass  # The new password is set either way.
    _remember(client, user)
