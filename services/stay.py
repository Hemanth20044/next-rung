"""Keeps people signed in when the page reloads, using one login cookie.

The cookie is HttpOnly, so no script on the page can read it. A Streamlit page
cannot set such a cookie itself. Instead the page is given a random ticket that
works once, and swaps it at /login-cookie (see server.py) for the real cookie.

Supabase changes the login token about once an hour and cancels the login if an old
one is reused, so tabs that share a cookie also share one Supabase client here. A
client can only be found with the secret token from that person's own cookie.
"""

import hashlib
import json
import re
import secrets
import threading
import time

import httpx
import streamlit as st
from starlette.requests import Request
from starlette.responses import Response
from supabase_auth.errors import AuthError, AuthRetryableError

from settings import STAY_SIGNED_IN_DAYS

COOKIE, PATH, HEADER = "next_rung_login", "/login-cookie", "X-Login-Ticket"
TICKET_SECONDS, TICKETS_MOST = 60, 1000
CLIENT_SECONDS, CLIENTS_MOST = 12 * 3600, 200
# Supabase's ways of saying that a login is over. Anything else may be temporary.
ENDED = {
    "validation_failed",
    "refresh_token_not_found",
    "refresh_token_already_used",
    "session_not_found",
    "session_expired",
    "user_not_found",
    "user_banned",
}


@st.cache_resource
def _memory() -> dict:
    return {"lock": threading.Lock(), "tickets": {}, "clients": {}}


def _put(name: str, key: str, value, seconds: int, most: int) -> None:
    now, box = time.time(), _memory()
    with box["lock"]:
        fresh = {k: v for k, v in box[name].items() if v[0] > now - seconds and k != key}
        while len(fresh) >= most:
            fresh.pop(next(iter(fresh)))
        box[name] = fresh | {key: (now, value)}


def _scrambled(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def _find_client(token: str) -> dict | None:
    box = _memory()
    with box["lock"]:
        when, login = box["clients"].get(_scrambled(token), (0, None))
    return login if when > time.time() - CLIENT_SECONDS else None


def _cookie() -> str:
    return str(st.context.cookies.get(COOKIE, ""))


def forget(client) -> None:
    """Make sure no cookie can lead back to this client."""
    box = _memory()
    with box["lock"]:
        box["clients"] = {
            k: v for k, v in box["clients"].items() if v[1]["client"] is not client
        }


def restore(new_client) -> None:
    """Sign the person back in from their cookie. Tried once for each page load."""
    state = st.session_state
    if "user" in state or "cookie_read" in state:
        return
    state.cookie_read = True
    found = re.fullmatch(r"([ks])\.([\w.-]{8,500})", _cookie())
    if not found:
        return
    keep, token = found.group(1) == "k", found.group(2)
    login = _find_client(token)
    if login is None:
        client = new_client()
        try:
            user = client.auth.refresh_session(token).user
        except (AuthRetryableError, httpx.HTTPError):
            return  # Supabase is out of reach. The cookie may still be good.
        except AuthError as error:
            state.cookie_clear = getattr(error, "code", None) in ENDED
            return
        login = {"client": client, "user": {"id": user.id, "email": user.email}}
    state.db_client, state.user, state.keep = login["client"], login["user"], keep


def _wanted() -> str | None:
    """What the cookie should hold: "" to remove it, or None to leave it alone."""
    state = st.session_state
    client = state.get("db_client")
    if not client or "user" not in state:
        return "" if state.get("cookie_clear") else None
    try:
        session = client.auth.get_session()
    except AuthError:
        return None  # The page explains this when it next needs the database.
    if session is None:  # Signed out in another tab.
        forget(client)
        state.clear()
        state.cookie_read = state.cookie_clear = True
        return ""
    token = session.refresh_token
    login = {"client": client, "user": state.user}
    _put("clients", _scrambled(token), login, CLIENT_SECONDS, CLIENTS_MOST)
    return f"{'k' if state.get('keep') else 's'}.{token}"


def sync() -> None:
    """Give the browser a new cookie when the login has changed."""
    # Always there, so the rest of the page never moves.
    st.html("<style>.st-key-login-cookie { display: none; }</style>")
    spot = st.container(key="login-cookie")
    wanted = _wanted()
    sent = st.session_state.get("cookie_sent")
    if wanted is None or (sent and sent["value"] == wanted and sent["done"]):
        return
    if sent is None and wanted and wanted == _cookie():
        st.session_state.cookie_sent = {"value": wanted, "done": True}
        return
    ticket, note = secrets.token_urlsafe(32), {"value": wanted, "done": False}
    _put("tickets", ticket, note, TICKET_SECONDS, TICKETS_MOST)
    st.session_state.cookie_sent = note
    # Only the ticket goes into the page, never the login token.
    spot.html(
        f"<script>fetch({json.dumps(PATH)}, {{method: 'POST', "
        f"headers: {{{json.dumps(HEADER)}: {json.dumps(ticket)}}}}}).catch(() => {{}});</script>",
        unsafe_allow_javascript=True,
    )


async def set_cookie(request: Request) -> Response:
    """Swap a ticket for the cookie. The special header keeps other websites out."""
    box = _memory()
    with box["lock"]:
        when, note = box["tickets"].pop(request.headers.get(HEADER, ""), (0, None))
    if note is None or when < time.time() - TICKET_SECONDS:
        return Response(status_code=403)
    response = Response(status_code=204, headers={"Cache-Control": "no-store"})
    on_this_computer = request.url.hostname in ("localhost", "127.0.0.1")
    rules = {"httponly": True, "samesite": "strict", "secure": not on_this_computer}
    if note["value"]:
        days = STAY_SIGNED_IN_DAYS if note["value"].startswith("k.") else None
        age = days * 86400 if days else None  # None: until the browser closes
        response.set_cookie(COOKIE, note["value"], max_age=age, **rules)
    else:
        response.delete_cookie(COOKIE, **rules)
    note["done"] = True
    return response
